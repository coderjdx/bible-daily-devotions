import json
import urllib.request
import websocket
import time
import base64
import os

ARTIFACT_DIR = "/Users/michdeleon/.gemini/antigravity/brain/b6419480-c78f-44a4-952a-2b474ae435f1"

console_errors = []
page_exceptions = []
msg_seq = 100


def get_ws_url():
    resp = urllib.request.urlopen("http://127.0.0.1:9222/json")
    targets = json.loads(resp.read().decode())
    for t in targets:
        if t.get("type") == "page" and "localhost:8080" in t.get("url", ""):
            return t["webSocketDebuggerUrl"]
    return targets[0]["webSocketDebuggerUrl"]


def next_id():
    global msg_seq
    msg_seq += 1
    return msg_seq


def cdp_call(ws, method, params=None):
    mid = next_id()
    req = {"id": mid, "method": method, "params": params or {}}
    ws.send(json.dumps(req))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("method") == "Runtime.consoleAPICalled":
            p = msg.get("params", {})
            if p.get("type") == "error":
                text = " ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", []))
                console_errors.append(text)
        elif msg.get("method") == "Runtime.exceptionThrown":
            details = msg.get("params", {}).get("exceptionDetails", {})
            page_exceptions.append(str(details))
        if msg.get("id") == mid:
            return msg


def evaluate(ws, expr):
    res = cdp_call(ws, "Runtime.evaluate", {
        "expression": expr,
        "awaitPromise": True,
        "returnByValue": True
    })
    if "exceptionDetails" in res:
        raise RuntimeError(f"JS Exception: {res['exceptionDetails']}")
    if "exceptionDetails" in res.get("result", {}):
        raise RuntimeError(f"JS Exception: {res['result']['exceptionDetails']}")
    return res.get("result", {}).get("result", {}).get("value")


def capture_screenshot(ws, path):
    shot = cdp_call(ws, "Page.captureScreenshot", {"format": "png"})
    data = base64.b64decode(shot["result"]["data"])
    with open(path, "wb") as f:
        f.write(data)
    print(f"Saved screenshot: {path}")


def run_tests():
    ws_url = get_ws_url()
    print(f"Connecting to {ws_url}...")
    ws = websocket.create_connection(ws_url, timeout=20)

    cdp_call(ws, "Runtime.enable")
    cdp_call(ws, "Page.enable")
    cdp_call(ws, "Emulation.setDeviceMetricsOverride", {
        "width": 393,
        "height": 852,
        "deviceScaleFactor": 2,
        "mobile": True
    })

    # Clear old SW & caches, reload cleanly
    evaluate(ws, """
    (async () => {
        if ('serviceWorker' in navigator) {
            const regs = await navigator.serviceWorker.getRegistrations();
            for (const r of regs) await r.unregister();
        }
        if ('caches' in window) {
            const keys = await caches.keys();
            for (const k of keys) await caches.delete(k);
        }
    })()
    """)

    cdp_call(ws, "Page.reload", {"ignoreCache": True})
    time.sleep(2.5)

    # Clean slate for test dates (today=2026-12-18, future=2026-12-24, coex=2026-12-13)
    evaluate(ws, """
    (async () => {
        await window.devotionStore.deleteAllData();
        window.devotionStore.setSetting('fired_event_reminders', {});
        await window.switchActiveMonth('2026-12', 18);
        window.switchView('home');
    })()
    """)
    time.sleep(0.4)
    console_errors.clear()
    page_exceptions.clear()

    # =========================================================================
    # TEST 1: Devotion Screen Must NOT Contain Church Special Event Option
    # =========================================================================
    print("\n=== TEST 1: Devotion Screen Clean (No Special Event Option) ===")
    t1 = evaluate(ws, """
    (async () => {
        window.switchView('devotion');
        await window.renderDevotion(18);
        await new Promise(r => setTimeout(r, 500));
        return {
            devotionCardExists: !!document.getElementById('devotion-special-event-card'),
            devotionBtnExists: !!document.getElementById('btn-devotion-special-event'),
            passagesRendered: document.querySelectorAll('.passage-card').length > 0
        };
    })()
    """)
    print("Test 1:", json.dumps(t1, indent=2))
    assert not t1["devotionCardExists"], "Special event card must be removed from devotion view"
    assert not t1["devotionBtnExists"], "Special event button must be removed from devotion view"
    assert t1["passagesRendered"], "Devotion passages should still render"
    capture_screenshot(ws, os.path.join(ARTIFACT_DIR, "screenshot_devotion_clean_no_event.png"))

    # =========================================================================
    # TEST 2: Home Screen Displays Church Special Events Card (Today + Future)
    # =========================================================================
    print("\n=== TEST 2: Home Screen Displays Special Events Card ===")
    t2 = evaluate(ws, """
    (async () => {
        window.switchView('home');
        await new Promise(r => setTimeout(r, 300));
        const card = document.getElementById('home-special-event-card');
        const btnToday = document.getElementById('btn-home-add-today-event');
        const btnFuture = document.getElementById('btn-home-add-future-event');
        return {
            cardVisible: card && getComputedStyle(card).display !== 'none',
            hasTodayBtn: !!btnToday,
            todayBtnText: document.getElementById('btn-home-add-today-text')?.textContent.trim(),
            hasFutureBtn: !!btnFuture,
            futureBtnText: btnFuture?.textContent.trim()
        };
    })()
    """)
    print("Test 2:", json.dumps(t2, indent=2))
    assert t2["cardVisible"] and t2["hasTodayBtn"] and t2["hasFutureBtn"], f"Home card missing: {t2}"
    assert "Add Today's Event" in t2["todayBtnText"], f"Expected Add Today's Event, got {t2['todayBtnText']}"
    assert "Add Future Event" in t2["futureBtnText"], f"Expected Add Future Event, got {t2['futureBtnText']}"

    # =========================================================================
    # TEST 3: Add Today's Special Event from Home (2026-12-18) w/ 2 Photos
    # =========================================================================
    print("\n=== TEST 3: Add Today's Special Event from Home ===")
    evaluate(ws, """
    (() => {
        document.getElementById('btn-home-add-today-event').click();
    })()
    """)
    time.sleep(0.35)

    t3_modal = evaluate(ws, """
    (() => ({
        active: document.getElementById('modal-sunday-service').classList.contains('active'),
        badge: document.getElementById('sunday-sheet-badge')?.textContent.trim(),
        dateVal: document.getElementById('special-event-date-input')?.value,
        hasTimeInput: !!document.getElementById('special-event-time-input'),
        hasReminderGroup: getComputedStyle(document.getElementById('special-event-reminder-group')).display !== 'none'
    }))()
    """)
    print("Test 3 modal:", json.dumps(t3_modal, indent=2))
    assert t3_modal["active"] and t3_modal["badge"] == "Church Special Event"
    assert t3_modal["dateVal"] == "2026-12-18" and t3_modal["hasTimeInput"] and t3_modal["hasReminderGroup"]

    t3_save = evaluate(ws, """
    (async () => {
        document.getElementById('sunday-attendance-toggle').checked = true;
        document.getElementById('sunday-attendance-toggle').dispatchEvent(new Event('change'));

        document.getElementById('special-event-name-input').value = 'Night of Thanksgiving & Praise';
        document.getElementById('special-event-time-input').value = '19:30';
        document.getElementById('sunday-title-input').value = 'Enter His Gates with Thanksgiving';
        document.getElementById('sunday-speaker-input').value = 'Pastor Mark Reyes';
        document.getElementById('sunday-notes-input').value = 'Celebrated God’s faithfulness all year long.';

        document.getElementById('sunday-tag-input').value = 'thanksgiving';
        document.getElementById('btn-add-sunday-tag').click();

        const tinyPng = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';
        await window.devotionStore.addSpecialEventImage('2026-12-18', tinyPng, 'thanksgiving-1.png');
        await window.devotionStore.addSpecialEventImage('2026-12-18', tinyPng, 'thanksgiving-2.png');

        document.getElementById('special-event-name-input').dispatchEvent(new Event('input'));
        await new Promise(r => setTimeout(r, 450));
        window.closeSundayModal();
        await new Promise(r => setTimeout(r, 350));

        const rec = await window.devotionStore.getSpecialEvent('2026-12-18');
        return {
            rec,
            todayBtnText: document.getElementById('btn-home-add-today-text')?.textContent.trim(),
            homeListCount: document.querySelectorAll('#home-special-events-list .home-special-event-row').length
        };
    })()
    """)
    print("Test 3 saved:", json.dumps({k: v for k, v in t3_save.items() if k != "rec"}, indent=2))
    assert t3_save["rec"]["eventName"] == "Night of Thanksgiving & Praise"
    assert t3_save["rec"]["eventTime"] == "19:30"
    assert len(t3_save["rec"]["images"]) == 2
    assert t3_save["todayBtnText"] == "Edit Today's Event"
    assert t3_save["homeListCount"] == 1

    # =========================================================================
    # TEST 4: Add Future Event (2026-12-24 @ 18:00) with Custom Reminders + ICS
    # =========================================================================
    print("\n=== TEST 4: Add Future Event (2026-12-24) with Reminders & ICS ===")
    evaluate(ws, """
    (() => {
        document.getElementById('btn-home-add-future-event').click();
    })()
    """)
    time.sleep(0.35)

    t4 = evaluate(ws, """
    (async () => {
        const defaultReminderOn = document.getElementById('special-event-reminder-toggle').checked;
        // Change date picker to Dec 24, 2026
        const dateInp = document.getElementById('special-event-date-input');
        dateInp.value = '2026-12-24';
        dateInp.dispatchEvent(new Event('change'));
        await new Promise(r => setTimeout(r, 250));

        document.getElementById('special-event-name-input').value = 'Christmas Eve Candlelight';
        document.getElementById('special-event-name-input').dispatchEvent(new Event('input'));

        const timeInp = document.getElementById('special-event-time-input');
        timeInp.value = '18:00';
        timeInp.dispatchEvent(new Event('change'));

        document.getElementById('sunday-title-input').value = 'The Light Has Come';
        document.getElementById('sunday-title-input').dispatchEvent(new Event('input'));

        // Select "1 day before" (1440) in addition to default "1 hour before" (60)
        const chip1d = document.querySelector('#special-event-reminder-chips .reminder-offset-chip[data-offset="1440"]');
        chip1d.click();
        await new Promise(r => setTimeout(r, 450));

        const icsText = window.buildSpecialEventIcs({
            date: '2026-12-24',
            eventTime: '18:00',
            eventName: 'Christmas Eve Candlelight',
            title: 'The Light Has Come',
            reminderEnabled: true,
            reminderOffsets: ['60', '1440']
        });

        window.closeSundayModal();
        await new Promise(r => setTimeout(r, 350));

        const savedRec = await window.devotionStore.getSpecialEvent('2026-12-24');
        const rows = Array.from(document.querySelectorAll('#home-special-events-list .home-special-event-row')).map(r => r.innerText);
        const countPill = document.getElementById('home-special-event-count-pill')?.textContent.trim();

        return {
            defaultReminderOn,
            savedRec,
            rows,
            countPill,
            icsValid: icsText.includes('BEGIN:VCALENDAR') && icsText.includes('DTSTART:20261224T180000') && icsText.includes('TRIGGER:-PT60M') && icsText.includes('TRIGGER:-PT1440M')
        };
    })()
    """)
    print("Test 4:", json.dumps(t4, indent=2))
    assert t4["defaultReminderOn"], "Future event modal should enable reminder by default"
    assert t4["savedRec"] and t4["savedRec"]["eventName"] == "Christmas Eve Candlelight"
    assert t4["savedRec"]["eventTime"] == "18:00"
    assert t4["savedRec"]["reminderEnabled"] is True
    assert set(t4["savedRec"]["reminderOffsets"]) == {"60", "1440"}, f"Unexpected offsets: {t4['savedRec']['reminderOffsets']}"
    assert t4["countPill"] == "2 Upcoming", f"Expected '2 Upcoming', got {t4['countPill']}"
    assert len(t4["rows"]) == 2 and "Christmas Eve Candlelight" in t4["rows"][1], f"Home upcoming list mismatch: {t4['rows']}"
    assert t4["icsValid"], "Generated .ics content invalid"
    capture_screenshot(ws, os.path.join(ARTIFACT_DIR, "screenshot_home_special_events.png"))

    # Capture screenshot of Future Event Modal with reminder chips open
    evaluate(ws, """
    (async () => {
        await window.openSpecialEventModal('2026-12-24');
        await new Promise(r => setTimeout(r, 250));
    })()
    """)
    capture_screenshot(ws, os.path.join(ARTIFACT_DIR, "screenshot_future_event_modal.png"))
    evaluate(ws, "window.closeSundayModal();")
    time.sleep(0.3)

    # =========================================================================
    # TEST 5: Event Reminder Scheduler Trigger & Deduplication
    # =========================================================================
    print("\n=== TEST 5: Event Reminder Scheduler Trigger & Deduplication ===")
    t5 = evaluate(ws, """
    (async () => {
        window.devotionStore.setSetting('fired_event_reminders', {});
        let callbackInfo = null;
        const prevCb = window.alarmService.onEventReminderTriggeredCallback;
        window.alarmService.onEventReminderTriggeredCallback = (info) => {
            callbackInfo = info;
            if (prevCb) prevCb(info);
        };

        // Dec 23 @ 18:05 (1 day before Dec 24 18:00 -> triggers 1440-min reminder only)
        const dayBeforeRun = await window.alarmService.checkEventReminders(new Date(2026, 11, 23, 18, 5, 0));
        // Dec 24 @ 17:05 (55 mins before 18:00 -> triggers 60-min reminder only)
        const hourBeforeRun = await window.alarmService.checkEventReminders(new Date(2026, 11, 24, 17, 5, 0));
        // Repeat call right after must not re-fire either reminder
        const duplicateRun = await window.alarmService.checkEventReminders(new Date(2026, 11, 24, 17, 6, 0));

        window.alarmService.onEventReminderTriggeredCallback = prevCb;
        const firedMap = window.devotionStore.getSetting('fired_event_reminders', {});
        return {
            dayBeforeLen: dayBeforeRun.length,
            dayBeforeMsg: dayBeforeRun[0]?.message,
            hourBeforeLen: hourBeforeRun.length,
            hourBeforeTitle: hourBeforeRun[0]?.title,
            hourBeforeMsg: hourBeforeRun[0]?.message,
            callbackFired: !!callbackInfo && callbackInfo.title.includes('Christmas Eve Candlelight'),
            duplicateLen: duplicateRun.length,
            firedKeys: Object.keys(firedMap)
        };
    })()
    """)
    print("Test 5:", json.dumps(t5, indent=2))
    assert t5["dayBeforeLen"] == 1 and "Tomorrow" in t5["dayBeforeMsg"], f"Unexpected dayBefore run: {t5}"
    assert t5["hourBeforeLen"] == 1 and "Christmas Eve Candlelight" in t5["hourBeforeTitle"]
    assert "1 hour" in t5["hourBeforeMsg"], f"Expected 1 hour label in body: {t5['hourBeforeMsg']}"
    assert t5["callbackFired"], "Reminder callback did not fire"
    assert t5["duplicateLen"] == 0, f"Reminder fired twice: {t5['duplicateLen']}"

    # =========================================================================
    # TEST 6: Calendar & Journal Integration for Today + Future Events
    # =========================================================================
    print("\n=== TEST 6: Calendar & Journal Integration ===")
    t6 = evaluate(ws, """
    (async () => {
        window.switchView('calendar');
        await new Promise(r => setTimeout(r, 400));

        const cells = document.querySelectorAll('#cal-days-grid .cal-day-cell:not(.empty)');
        let c18 = null, c24 = null;
        cells.forEach(c => {
            const n = c.querySelector('.day-num')?.textContent.trim();
            if (n === '18') c18 = c;
            if (n === '24') c24 = c;
        });

        const evItems = Array.from(document.querySelectorAll('#cal-special-events-list .cal-special-event-item')).map(i => i.innerText);

        window.switchView('journal');
        document.getElementById('journal-month-select').value = '2026-12';
        document.getElementById('journal-month-select').dispatchEvent(new Event('change'));
        await new Promise(r => setTimeout(r, 400));

        const journalSpecial = Array.from(document.querySelectorAll('#journal-entries-list .journal-entry-card.special-event-entry')).map(c => c.innerText);

        document.getElementById('btn-journal-cat-gallery').click();
        await new Promise(r => setTimeout(r, 300));
        const galleryCount = document.querySelectorAll('#journal-gallery-grid .gallery-tile').length;

        // Return to calendar for screenshot
        document.getElementById('btn-journal-cat-all').click();
        window.switchView('calendar');
        await new Promise(r => setTimeout(r, 350));

        return {
            c18HasEvent: c18?.classList.contains('has-special-event'),
            c24HasEvent: c24?.classList.contains('has-special-event'),
            c24Dot: c24?.querySelector('.cal-event-dot')?.textContent,
            evItems,
            journalSpecialCount: journalSpecial.length,
            journalHasUpcoming: journalSpecial.some(t => t.includes('Christmas Eve Candlelight') && t.includes('Upcoming')),
            galleryCount
        };
    })()
    """)
    print("Test 6:", json.dumps(t6, indent=2))
    assert t6["c18HasEvent"] and t6["c24HasEvent"] and t6["c24Dot"] == "🌟"
    assert len(t6["evItems"]) == 2
    assert t6["journalSpecialCount"] == 2 and t6["journalHasUpcoming"]
    assert t6["galleryCount"] == 2
    capture_screenshot(ws, os.path.join(ARTIFACT_DIR, "screenshot_calendar_future_event.png"))

    # =========================================================================
    # TEST 7: Delete Cleans Up Home, Calendar & Store
    # =========================================================================
    print("\n=== TEST 7: Delete Cleans Up Home & Calendar ===")
    t7 = evaluate(ws, """
    (async () => {
        await window.devotionStore.deleteSpecialEvent('2026-12-18');
        await window.devotionStore.deleteSpecialEvent('2026-12-24');
        window.devotionStore.setSetting('fired_event_reminders', {});
        window.switchView('home');
        await window.renderHome();
        await window.renderCalendar();
        await new Promise(r => setTimeout(r, 300));

        const cells = document.querySelectorAll('#cal-days-grid .cal-day-cell:not(.empty)');
        let c24HasEv = false;
        cells.forEach(c => {
            if (c.querySelector('.day-num')?.textContent.trim() === '24') {
                c24HasEv = c.classList.contains('has-special-event');
            }
        });

        return {
            homeRows: document.querySelectorAll('#home-special-events-list .home-special-event-row').length,
            homeCountPillVisible: getComputedStyle(document.getElementById('home-special-event-count-pill')).display !== 'none',
            todayBtnText: document.getElementById('btn-home-add-today-text')?.textContent.trim(),
            c24HasEv
        };
    })()
    """)
    print("Test 7:", json.dumps(t7, indent=2))
    assert t7["homeRows"] == 0 and not t7["homeCountPillVisible"] and not t7["c24HasEv"]
    assert t7["todayBtnText"] == "Add Today's Event"

    ws.close()
    assert len(console_errors) == 0, f"Console errors encountered: {console_errors}"
    assert len(page_exceptions) == 0, f"Page exceptions encountered: {page_exceptions}"

    print("\n" + "=" * 64)
    print(" ALL 7 HOME SPECIAL EVENT & FUTURE REMINDER TESTS PASSED! ")
    print("=" * 64)


if __name__ == "__main__":
    run_tests()
