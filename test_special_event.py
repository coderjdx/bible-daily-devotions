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

    # Clean slate & verify future event modal navigates to January 2027 dynamically
    evaluate(ws, """
    (async () => {
        await window.devotionStore.deleteAllData();
        window.devotionStore.setSetting('fired_event_reminders', {});
        await window.switchActiveMonth('2026-12', 31);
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
        await window.renderDevotion(31);
        await new Promise(r => setTimeout(r, 400));
        const devotionCardExists = !!document.getElementById('devotion-special-event-card');

        window.switchView('home');
        await new Promise(r => setTimeout(r, 250));
        document.getElementById('btn-home-add-today-event').click();
        await new Promise(r => setTimeout(r, 250));

        const attCardTodayDisplay = getComputedStyle(document.getElementById('sunday-attendance-card')).display;
        document.getElementById('sunday-attendance-toggle').checked = true;
        document.getElementById('sunday-attendance-toggle').dispatchEvent(new Event('change'));
        document.getElementById('special-event-name-input').value = 'New Year Eve Watchnight';
        document.getElementById('special-event-time-input').value = '21:00';
        document.getElementById('sunday-title-input').value = 'Entering 2027 with Praise';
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

        // Advance to January 2027 where all dates are future
        document.getElementById('btn-future-cal-next').click();
        await new Promise(r => setTimeout(r, 150));
        const nextMonthLabel = document.getElementById('future-cal-month-label')?.textContent.trim();
        const jan1Enabled = !document.querySelector('#future-cal-grid .future-cal-cell[data-date="2027-01-01"]')?.disabled;

        return { modalActive, hasNoAttendanceToggle, monthLabel, pastDisabledCount, nextMonthLabel, jan1Enabled };
    })()
    """)
    print("Test 2:", json.dumps(t2, indent=2))
    assert t2["modalActive"] and t2["hasNoAttendanceToggle"]
    assert t2["pastDisabledCount"] == 31
    assert t2["nextMonthLabel"] == "January 2027" and t2["jan1Enabled"]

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

        // Multi-select Jan 4, 5, 6 (out of order to verify chronological sort)
        document.querySelector('#future-cal-grid .future-cal-cell[data-date="2027-01-06"]').click();
        document.querySelector('#future-cal-grid .future-cal-cell[data-date="2027-01-04"]').click();
        document.querySelector('#future-cal-grid .future-cal-cell[data-date="2027-01-05"]').click();
        await new Promise(r => setTimeout(r, 150));

        const nightBadges = ['2027-01-04', '2027-01-05', '2027-01-06'].map(ds =>
            document.querySelector(`#future-cal-grid .future-cal-cell[data-date="${ds}"] .future-cal-cell-badge`)?.textContent
        );
        const nightChips = Array.from(document.querySelectorAll('#future-selected-chips .future-selected-chip')).map(c => c.textContent);
        const nightBtnText = document.getElementById('btn-save-future-event-text')?.textContent.trim();
        const nightPeriodClass = document.getElementById('future-event-period-badge')?.className;

        document.querySelector('#future-event-reminder-chips .reminder-offset-chip[data-offset="1440"]').click();
        return { nightBadges, nightChips, nightBtnText, nightPeriodClass };
    })()
    """)
    print("Test 3 (Night mode):", json.dumps(t3, indent=2))
    assert t3["nightBadges"] == ["N1", "N2", "N3"], f"Expected N1..N3, got {t3['nightBadges']}"
    assert all("Night " in c for c in t3["nightChips"])
    assert t3["nightBtnText"] == "Schedule 3 Nights"
    assert "is-night" in t3["nightPeriodClass"]

    t3b = evaluate(ws, """
    (async () => {
        const timeInp = document.getElementById('future-event-time-input');
        timeInp.value = '09:00';
        timeInp.dispatchEvent(new Event('change'));
        await new Promise(r => setTimeout(r, 150));

        const dayBadges = ['2027-01-04', '2027-01-05', '2027-01-06'].map(ds =>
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

    t4 = evaluate(ws, """
    (async () => {
        const timeInp = document.getElementById('future-event-time-input');
        timeInp.value = '19:00';
        timeInp.dispatchEvent(new Event('change'));
        await new Promise(r => setTimeout(r, 100));
        document.getElementById('btn-save-future-event').click();
        await new Promise(r => setTimeout(r, 400));

        document.getElementById('btn-home-add-future-event').click();
        await new Promise(r => setTimeout(r, 200));
        document.getElementById('btn-future-cal-next').click();
        await new Promise(r => setTimeout(r, 150));
        document.getElementById('future-event-name-input').value = 'Youth Equipping Summit';
        const fTime = document.getElementById('future-event-time-input');
        fTime.value = '09:00';
        fTime.dispatchEvent(new Event('change'));
        document.querySelector('#future-cal-grid .future-cal-cell[data-date="2027-01-11"]').click();
        document.querySelector('#future-cal-grid .future-cal-cell[data-date="2027-01-12"]').click();
        await new Promise(r => setTimeout(r, 150));
        document.getElementById('btn-save-future-event').click();
        await new Promise(r => setTimeout(r, 450));

        const r1 = await window.devotionStore.getSpecialEvent('2027-01-04');
        const r2 = await window.devotionStore.getSpecialEvent('2027-01-05');
        const r3 = await window.devotionStore.getSpecialEvent('2027-01-06');
        const r4 = await window.devotionStore.getSpecialEvent('2027-01-11');
        const r5 = await window.devotionStore.getSpecialEvent('2027-01-12');
        const homeRows = Array.from(document.querySelectorAll('#home-special-events-list .home-special-event-row')).map(r => r.innerText);
        const countPill = document.getElementById('home-special-event-count-pill')?.textContent.trim();

        return {
            names: [r1?.eventName, r2?.eventName, r3?.eventName, r4?.eventName, r5?.eventName],
            labels: [r1?.dayLabel, r2?.dayLabel, r3?.dayLabel, r4?.dayLabel, r5?.dayLabel],
            attendedFlags: [r1?.attended, r2?.attended, r3?.attended, r4?.attended, r5?.attended],
            remindersEnabled: [r1?.reminderEnabled, r4?.reminderEnabled],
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
    ]
    assert t4["labels"] == ["Night 1", "Night 2", "Night 3", "Day 1", "Day 2"]
    assert all(a is False for a in t4["attendedFlags"])
    assert all(t4["remindersEnabled"])
    assert t4["countPill"] == "6 Upcoming"

    # =========================================================================
    # TEST 4b: Editing a Future Event Hides "I attended" Checkbox Completely
    # =========================================================================
    print("\n=== TEST 4b: Edit Future Event Hides Attendance Checkbox ===")
    t4b = evaluate(ws, """
    (async () => {
        await window.openSpecialEventModal('2027-01-04');
        await new Promise(r => setTimeout(r, 250));
        const modalActive = document.getElementById('modal-sunday-service').classList.contains('active');
        const attDisplay = getComputedStyle(document.getElementById('sunday-attendance-card')).display;
        const evName = document.getElementById('special-event-name-input')?.value;
        return { modalActive, attDisplay, evName };
    })()
    """)
    print("Test 4b:", json.dumps(t4b, indent=2))
    assert t4b["modalActive"] and t4b["attDisplay"] == "none"
    assert t4b["evName"] == "Revival & Prayer Week — Night 1"
    evaluate(ws, "window.closeSundayModal();")
    time.sleep(0.25)

    # =========================================================================
    # TEST 5: Future Event Reminder Trigger & Calendar Marks
    # =========================================================================
    print("\n=== TEST 5: Reminder Scheduler & Calendar Integration ===")
    t5 = evaluate(ws, """
    (async () => {
        window.devotionStore.setSetting('fired_event_reminders', {});
        const fired1 = await window.alarmService.checkEventReminders(new Date(2027, 0, 4, 18, 5, 0));
        const firedDup = await window.alarmService.checkEventReminders(new Date(2027, 0, 4, 18, 6, 0));

        await window.switchActiveMonth('2027-01');
        window.switchView('calendar');
        await new Promise(r => setTimeout(r, 350));
        const markedDays = [];
        document.querySelectorAll('#cal-days-grid .cal-day-cell.has-special-event .day-num').forEach(el => {
            markedDays.push(el.textContent.trim());
        });

        for (const ds of ['2026-12-31', '2027-01-04', '2027-01-05', '2027-01-06', '2027-01-11', '2027-01-12']) {
            await window.devotionStore.deleteSpecialEvent(ds);
        }
        window.devotionStore.setSetting('fired_event_reminders', {});
        await window.switchActiveMonth('2026-12', 31);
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
    for d in ["4", "5", "6", "11", "12"]:
        assert d in t5["markedDays"], f"Calendar missing special event marker for Jan {d}: {t5['markedDays']}"

    ws.close()
    assert len(console_errors) == 0, f"Console errors encountered: {console_errors}"
    assert len(page_exceptions) == 0, f"Page exceptions encountered: {page_exceptions}"

    print("\n" + "=" * 68)
    print(" ALL FUTURE EVENT CALENDAR PICKER & DAY/NIGHT AUTO-LABEL TESTS PASSED! ")
    print("=" * 68)


if __name__ == "__main__":
    run_tests()
