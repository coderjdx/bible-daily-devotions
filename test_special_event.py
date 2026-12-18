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

    # Clean slate for test dates (today=2026-12-18)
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
    # TEST 1: Devotion Screen Clean & Today's Event Modal Shows Attendance
    # =========================================================================
    print("\n=== TEST 1: Devotion Clean & Today's Event Shows Attendance ===")
    t1 = evaluate(ws, """
    (async () => {
        window.switchView('devotion');
        await window.renderDevotion(18);
        await new Promise(r => setTimeout(r, 400));
        const devotionCardExists = !!document.getElementById('devotion-special-event-card');

        window.switchView('home');
        await new Promise(r => setTimeout(r, 250));
        document.getElementById('btn-home-add-today-event').click();
        await new Promise(r => setTimeout(r, 250));

        const attCardTodayDisplay = getComputedStyle(document.getElementById('sunday-attendance-card')).display;
        document.getElementById('sunday-attendance-toggle').checked = true;
        document.getElementById('sunday-attendance-toggle').dispatchEvent(new Event('change'));
        document.getElementById('special-event-name-input').value = 'Night of Thanksgiving & Praise';
        document.getElementById('special-event-time-input').value = '19:30';
        document.getElementById('sunday-title-input').value = 'Enter His Gates';
        document.getElementById('special-event-name-input').dispatchEvent(new Event('input'));
        await new Promise(r => setTimeout(r, 400));
        window.closeSundayModal();
        await new Promise(r => setTimeout(r, 250));

        return { devotionCardExists, attCardTodayDisplay };
    })()
    """)
    print("Test 1:", json.dumps(t1, indent=2))
    assert not t1["devotionCardExists"]
    assert t1["attCardTodayDisplay"] != "none", "Today's event must still allow attendance tracking"

    # =========================================================================
    # TEST 2: Dedicated Future Event Modal Opens Calendar Multi-Select Picker
    # =========================================================================
    print("\n=== TEST 2: Dedicated Future Event Calendar Picker & Past Disabled ===")
    evaluate(ws, """
    (() => {
        document.getElementById('btn-home-add-future-event').click();
    })()
    """)
    time.sleep(0.35)

    t2 = evaluate(ws, """
    (async () => {
        const modalActive = document.getElementById('modal-future-event').classList.contains('active');
        const hasNoAttendanceToggle = !document.querySelector('#modal-future-event #sunday-attendance-toggle');
        const monthLabel = document.getElementById('future-cal-month-label')?.textContent.trim();
        const pastDisabledCount = document.querySelectorAll('#future-cal-grid .future-cal-cell.past-disabled:disabled').length;
        const dec18Disabled = document.querySelector('#future-cal-grid .future-cal-cell[data-date="2026-12-18"]')?.disabled;
        const dec19Enabled = !document.querySelector('#future-cal-grid .future-cal-cell[data-date="2026-12-19"]')?.disabled;

        // Check month navigation to January 2027 and back
        document.getElementById('btn-future-cal-next').click();
        await new Promise(r => setTimeout(r, 150));
        const nextMonthLabel = document.getElementById('future-cal-month-label')?.textContent.trim();
        document.getElementById('btn-future-cal-prev').click();
        await new Promise(r => setTimeout(r, 150));

        return { modalActive, hasNoAttendanceToggle, monthLabel, pastDisabledCount, dec18Disabled, dec19Enabled, nextMonthLabel };
    })()
    """)
    print("Test 2:", json.dumps(t2, indent=2))
    assert t2["modalActive"] and t2["hasNoAttendanceToggle"]
    assert t2["monthLabel"] == "December 2026"
    assert t2["pastDisabledCount"] == 18 and t2["dec18Disabled"] and t2["dec19Enabled"]
    assert t2["nextMonthLabel"] == "January 2027"

    # =========================================================================
    # TEST 3: Multi-Select Dates + Live Night 1..3 & Day 1..3 Auto-Labeling
    # =========================================================================
    print("\n=== TEST 3: Multi-Select Calendar & Night/Day Auto-Labeling ===")
    t3 = evaluate(ws, """
    (async () => {
        document.getElementById('future-event-name-input').value = 'Revival & Prayer Week';
        document.getElementById('future-event-theme-input').value = 'Fresh Fire';
        document.getElementById('future-event-speaker-input').value = 'Pastor Mark Reyes';

        const timeInp = document.getElementById('future-event-time-input');
        timeInp.value = '19:00';
        timeInp.dispatchEvent(new Event('change'));

        // Multi-select Dec 21, Dec 22, Dec 23 (select out of order to verify chronological sort!)
        document.querySelector('#future-cal-grid .future-cal-cell[data-date="2026-12-23"]').click();
        document.querySelector('#future-cal-grid .future-cal-cell[data-date="2026-12-21"]').click();
        document.querySelector('#future-cal-grid .future-cal-cell[data-date="2026-12-22"]').click();
        await new Promise(r => setTimeout(r, 150));

        const nightBadges = ['2026-12-21', '2026-12-22', '2026-12-23'].map(ds =>
            document.querySelector(`#future-cal-grid .future-cal-cell[data-date="${ds}"] .future-cal-cell-badge`)?.textContent
        );
        const nightChips = Array.from(document.querySelectorAll('#future-selected-chips .future-selected-chip')).map(c => c.textContent);
        const nightBtnText = document.getElementById('btn-save-future-event-text')?.textContent.trim();
        const nightPeriodClass = document.getElementById('future-event-period-badge')?.className;

        // Also select 1 day before reminder in addition to 1 hour before
        document.querySelector('#future-event-reminder-chips .reminder-offset-chip[data-offset="1440"]').click();
        return { nightBadges, nightChips, nightBtnText, nightPeriodClass };
    })()
    """)
    print("Test 3 (Night mode):", json.dumps(t3, indent=2))
    assert t3["nightBadges"] == ["N1", "N2", "N3"], f"Expected N1..N3, got {t3['nightBadges']}"
    assert all("Night " in c for c in t3["nightChips"]), f"Expected Night labels in chips: {t3['nightChips']}"
    assert t3["nightBtnText"] == "Schedule 3 Nights", f"Unexpected btn text: {t3['nightBtnText']}"
    assert "is-night" in t3["nightPeriodClass"]
    capture_screenshot(ws, os.path.join(ARTIFACT_DIR, "screenshot_future_calendar_modal_night.png"))

    # Toggle time to 09:00 AM and verify labels dynamically switch to Day 1..3, then switch back to 19:00 and save Nights
    t3b = evaluate(ws, """
    (async () => {
        const timeInp = document.getElementById('future-event-time-input');
        timeInp.value = '09:00';
        timeInp.dispatchEvent(new Event('change'));
        await new Promise(r => setTimeout(r, 150));

        const dayBadges = ['2026-12-21', '2026-12-22', '2026-12-23'].map(ds =>
            document.querySelector(`#future-cal-grid .future-cal-cell[data-date="${ds}"] .future-cal-cell-badge`)?.textContent
        );
        const dayChips = Array.from(document.querySelectorAll('#future-selected-chips .future-selected-chip')).map(c => c.textContent);
        const dayBtnText = document.getElementById('btn-save-future-event-text')?.textContent.trim();
        const dayPeriodClass = document.getElementById('future-event-period-badge')?.className;
        return { dayBadges, dayChips, dayBtnText, dayPeriodClass };
    })()
    """)
    print("Test 3b (Day mode toggle):", json.dumps(t3b, indent=2))
    assert t3b["dayBadges"] == ["D1", "D2", "D3"]
    assert all("Day " in c for c in t3b["dayChips"])
    assert t3b["dayBtnText"] == "Schedule 3 Days"
    assert "is-day" in t3b["dayPeriodClass"]
    capture_screenshot(ws, os.path.join(ARTIFACT_DIR, "screenshot_future_calendar_modal_day.png"))

    # Save Dec 21-23 as 19:00 Nights, then also schedule Dec 28-29 as 09:00 Days
    t4 = evaluate(ws, """
    (async () => {
        const timeInp = document.getElementById('future-event-time-input');
        timeInp.value = '19:00';
        timeInp.dispatchEvent(new Event('change'));
        await new Promise(r => setTimeout(r, 100));
        document.getElementById('btn-save-future-event').click();
        await new Promise(r => setTimeout(r, 400));

        // Now schedule a 2-day morning conference (Dec 28 & Dec 29 @ 09:00)
        document.getElementById('btn-home-add-future-event').click();
        await new Promise(r => setTimeout(r, 250));
        document.getElementById('future-event-name-input').value = 'Youth Equipping Summit';
        const fTime = document.getElementById('future-event-time-input');
        fTime.value = '09:00';
        fTime.dispatchEvent(new Event('change'));
        document.querySelector('#future-cal-grid .future-cal-cell[data-date="2026-12-28"]').click();
        document.querySelector('#future-cal-grid .future-cal-cell[data-date="2026-12-29"]').click();
        await new Promise(r => setTimeout(r, 150));
        document.getElementById('btn-save-future-event').click();
        await new Promise(r => setTimeout(r, 450));

        const r21 = await window.devotionStore.getSpecialEvent('2026-12-21');
        const r22 = await window.devotionStore.getSpecialEvent('2026-12-22');
        const r23 = await window.devotionStore.getSpecialEvent('2026-12-23');
        const r28 = await window.devotionStore.getSpecialEvent('2026-12-28');
        const r29 = await window.devotionStore.getSpecialEvent('2026-12-29');

        const homeRows = Array.from(document.querySelectorAll('#home-special-events-list .home-special-event-row')).map(r => r.innerText);
        const countPill = document.getElementById('home-special-event-count-pill')?.textContent.trim();

        return {
            names: [r21?.eventName, r22?.eventName, r23?.eventName, r28?.eventName, r29?.eventName],
            labels: [r21?.dayLabel, r22?.dayLabel, r23?.dayLabel, r28?.dayLabel, r29?.dayLabel],
            attendedFlags: [r21?.attended, r22?.attended, r23?.attended, r28?.attended, r29?.attended],
            remindersEnabled: [r21?.reminderEnabled, r28?.reminderEnabled],
            homeRows,
            countPill
        };
    })()
    """)
    print("Test 4:", json.dumps(t4, indent=2))
    assert t4["names"] == [
        "Revival & Prayer Week — Night 1",
        "Revival & Prayer Week — Night 2",
        "Revival & Prayer Week — Night 3",
        "Youth Equipping Summit — Day 1",
        "Youth Equipping Summit — Day 2"
    ], f"Unexpected saved event names: {t4['names']}"
    assert t4["labels"] == ["Night 1", "Night 2", "Night 3", "Day 1", "Day 2"]
    assert all(a is False for a in t4["attendedFlags"]), "Future events must have attended === false"
    assert all(t4["remindersEnabled"])
    assert t4["countPill"] == "6 Upcoming"
    assert len(t4["homeRows"]) == 6
    capture_screenshot(ws, os.path.join(ARTIFACT_DIR, "screenshot_home_multiday_events.png"))

    # =========================================================================
    # TEST 4b: Editing a Future Event Hides "I attended" Checkbox Completely
    # =========================================================================
    print("\n=== TEST 4b: Edit Future Event Hides Attendance Checkbox ===")
    t4b = evaluate(ws, """
    (async () => {
        await window.openSpecialEventModal('2026-12-21');
        await new Promise(r => setTimeout(r, 250));
        const modalActive = document.getElementById('modal-sunday-service').classList.contains('active');
        const attDisplay = getComputedStyle(document.getElementById('sunday-attendance-card')).display;
        const evName = document.getElementById('special-event-name-input')?.value;
        return { modalActive, attDisplay, evName };
    })()
    """)
    print("Test 4b:", json.dumps(t4b, indent=2))
    assert t4b["modalActive"] and t4b["attDisplay"] == "none", f"Attendance card must be hidden for future events, got display={t4b['attDisplay']}"
    assert t4b["evName"] == "Revival & Prayer Week — Night 1"
    capture_screenshot(ws, os.path.join(ARTIFACT_DIR, "screenshot_future_edit_no_attendance.png"))
    evaluate(ws, "window.closeSundayModal();")
    time.sleep(0.25)

    # =========================================================================
    # TEST 5: Future Event Reminder Trigger & Calendar Marks
    # =========================================================================
    print("\n=== TEST 5: Reminder Scheduler & Calendar Integration ===")
    t5 = evaluate(ws, """
    (async () => {
        window.devotionStore.setSetting('fired_event_reminders', {});
        // Dec 21 @ 18:05 (55m before Night 1 @ 19:00 -> fires 60-min reminder)
        const fired1 = await window.alarmService.checkEventReminders(new Date(2026, 11, 21, 18, 5, 0));
        const firedDup = await window.alarmService.checkEventReminders(new Date(2026, 11, 21, 18, 6, 0));

        window.switchView('calendar');
        await new Promise(r => setTimeout(r, 350));
        const markedDays = [];
        document.querySelectorAll('#cal-days-grid .cal-day-cell.has-special-event .day-num').forEach(el => {
            markedDays.push(el.textContent.trim());
        });

        // Clean up all seeded events
        for (const ds of ['2026-12-18', '2026-12-21', '2026-12-22', '2026-12-23', '2026-12-28', '2026-12-29']) {
            await window.devotionStore.deleteSpecialEvent(ds);
        }
        window.devotionStore.setSetting('fired_event_reminders', {});
        await window.renderHome();
        await window.renderCalendar();

        return {
            firedCount: fired1.length,
            firedTitles: fired1.map(f => f.title),
            firedDupCount: firedDup.length,
            markedDays
        };
    })()
    """)
    print("Test 5:", json.dumps(t5, indent=2))
    assert any("Revival & Prayer Week — Night 1" in t for t in t5["firedTitles"])
    assert t5["firedDupCount"] == 0
    for d in ["18", "21", "22", "23", "28", "29"]:
        assert d in t5["markedDays"], f"Calendar missing special event marker for day {d}: {t5['markedDays']}"

    ws.close()
    assert len(console_errors) == 0, f"Console errors encountered: {console_errors}"
    assert len(page_exceptions) == 0, f"Page exceptions encountered: {page_exceptions}"

    print("\n" + "=" * 68)
    print(" ALL FUTURE EVENT CALENDAR PICKER & DAY/NIGHT AUTO-LABEL TESTS PASSED! ")
    print("=" * 68)


if __name__ == "__main__":
    run_tests()
