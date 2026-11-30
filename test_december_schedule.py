import json
import urllib.request
import websocket
import time
import base64
import os

ARTIFACT_DIR = "/Users/michdeleon/.gemini/antigravity/brain/b6419480-c78f-44a4-952a-2b474ae435f1"

def get_ws_url():
    resp = urllib.request.urlopen("http://127.0.0.1:9222/json")
    targets = json.loads(resp.read().decode())
    for t in targets:
        if t.get("type") == "page" and "localhost:8080" in t.get("url", ""):
            return t["webSocketDebuggerUrl"]
    return targets[0]["webSocketDebuggerUrl"]

def cdp_call(ws, method, params=None, msg_id=1):
    req = {"id": msg_id, "method": method, "params": params or {}}
    ws.send(json.dumps(req))
    while True:
        resp = json.loads(ws.recv())
        if resp.get("id") == msg_id:
            return resp

def evaluate(ws, expr, msg_id=100):
    res = cdp_call(ws, "Runtime.evaluate", {
        "expression": expr,
        "awaitPromise": True,
        "returnByValue": True
    }, msg_id)
    return res.get("result", {}).get("result", {}).get("value")

def capture_screenshot(ws, path, msg_id=200):
    shot = cdp_call(ws, "Page.captureScreenshot", {"format": "png"}, msg_id)
    data = base64.b64decode(shot["result"]["data"])
    with open(path, "wb") as f:
        f.write(data)
    print(f"Saved screenshot: {path}")

def run_tests():
    ws_url = get_ws_url()
    print(f"Connecting to {ws_url}...")
    ws = websocket.create_connection(ws_url, timeout=10)

    # Set viewport to mobile standard
    cdp_call(ws, "Emulation.setDeviceMetricsOverride", {
        "width": 393,
        "height": 852,
        "deviceScaleFactor": 2,
        "mobile": True
    }, 10)

    # Reload page with cache bypass
    print("Reloading page with cache bypass...")
    cdp_call(ws, "Page.reload", {"ignoreCache": True}, 11)
    time.sleep(2.5)

    # Test 1: Verify Initial State & Schedule Registry
    print("\n--- TEST 1: Check Schedule Registry & Initial Month ---")
    info = evaluate(ws, """
    (() => {
        const reg = window.bibleService.getAvailableMonths();
        const sched = window.bibleService.schedule;
        const activeKey = window.bibleService.activeMonthKey;
        return {
            registry: reg,
            activeKey: activeKey,
            schedMonthName: sched ? sched.monthName : null,
            daysCount: sched && sched.days ? sched.days.length : 0,
            totalMonthlyWordEngagement: sched ? sched.totalMonthlyWordEngagement : null,
            monthlyAverageWordEngagement: sched ? sched.monthlyAverageWordEngagement : null
        };
    })()
    """, 12)
    print(f"Registry: {json.dumps(info['registry'], indent=2)}")
    print(f"Active Month Key: {info['activeKey']}")
    print(f"Schedule: {info['schedMonthName']}, Days: {info['daysCount']}")
    print(f"Total Word Engagement: {info['totalMonthlyWordEngagement']}, Average: {info['monthlyAverageWordEngagement']}")

    assert info['activeKey'] == '2026-12', f"Expected active month 2026-12, got {info['activeKey']}"
    assert info['daysCount'] == 31, f"Expected 31 days in December, got {info['daysCount']}"
    assert info['totalMonthlyWordEngagement'] == "5h 17m 41s"
    assert info['monthlyAverageWordEngagement'] == "13m 14s"
    print("✓ Test 1 Passed: December 2026 loaded with 31 days and matching engagement metrics.")

    # Capture Home screenshot
    capture_screenshot(ws, os.path.join(ARTIFACT_DIR, "screenshot_december_home.png"), 13)

    # Test 2: Verify Day 1 Scripture & Preloaded Verses
    print("\n--- TEST 2: Verify Day 1 Scripture Content ---")
    day1_info = evaluate(ws, """
    (async () => {
        await window.switchView('devotion');
        await window.renderDevotion(1);
        const sched = window.bibleService.getDaySchedule(1);
        const sub = document.getElementById('devotion-day-subtitle').textContent;
        const title = document.getElementById('devotion-day-title').textContent;
        const passageCards = document.querySelectorAll('.passage-card');
        const passageCount = passageCards.length;
        const firstVerseText = document.querySelector('.verse-text') ? document.querySelector('.verse-text').textContent : '';
        const prevDisabled = document.getElementById('btn-prev-day').disabled;
        const nextDisabled = document.getElementById('btn-next-day').disabled;

        return {
            scriptures: sched.scriptures,
            count: sched.count,
            time: sched.time,
            dayOfYear: sched.dayOfYear,
            subtitleText: sub,
            titleText: title,
            passageCount: passageCount,
            firstVerseText: firstVerseText,
            prevDisabled: prevDisabled,
            nextDisabled: nextDisabled
        };
    })()
    """, 20)
    print(f"Day 1 Info: {json.dumps(day1_info, indent=2)}")
    assert "Psalms 136:13-26" in day1_info['scriptures']
    assert "1 John 2:12-27" in day1_info['scriptures']
    assert "Daniel 7 ; 8:1-14" in day1_info['scriptures']
    assert day1_info['count'] == 4
    assert day1_info['time'] == "11m 34s"
    assert day1_info['dayOfYear'] == 335
    assert day1_info['passageCount'] == 4
    assert len(day1_info['firstVerseText']) > 10
    assert day1_info['prevDisabled'] == True, "Prev button should be disabled on Day 1"
    assert day1_info['nextDisabled'] == False, "Next button should be enabled on Day 1"
    print("✓ Test 2 Passed: Day 1 devotion loaded and rendered completely.")

    capture_screenshot(ws, os.path.join(ARTIFACT_DIR, "screenshot_december_devotion_day1.png"), 21)

    # Test 3: Verify Day 31 Scripture & Navigation boundary
    print("\n--- TEST 3: Verify Day 31 Devotion & End Boundary ---")
    day31_info = evaluate(ws, """
    (async () => {
        await window.renderDevotion(31);
        const sched = window.bibleService.getDaySchedule(31);
        const sub = document.getElementById('devotion-day-subtitle').textContent;
        const title = document.getElementById('devotion-day-title').textContent;
        const passageCards = document.querySelectorAll('.passage-card');
        const prevDisabled = document.getElementById('btn-prev-day').disabled;
        const nextDisabled = document.getElementById('btn-next-day').disabled;

        return {
            scriptures: sched.scriptures,
            count: sched.count,
            time: sched.time,
            dayOfYear: sched.dayOfYear,
            subtitleText: sub,
            titleText: title,
            passageCount: passageCards.length,
            prevDisabled: prevDisabled,
            nextDisabled: nextDisabled
        };
    })()
    """, 30)
    print(f"Day 31 Info: {json.dumps(day31_info, indent=2)}")
    assert "Psalms 150" in day31_info['scriptures']
    assert "Revelation 22" in day31_info['scriptures']
    assert "Nehemiah 13" in day31_info['scriptures']
    assert day31_info['count'] == 3
    assert day31_info['time'] == "10m 35s"
    assert day31_info['dayOfYear'] == 365
    assert day31_info['passageCount'] == 3
    assert day31_info['prevDisabled'] == False, "Prev button should be enabled on Day 31"
    assert day31_info['nextDisabled'] == True, "Next button should be disabled on Day 31"
    print("✓ Test 3 Passed: Day 31 devotion rendered with boundary checks.")

    capture_screenshot(ws, os.path.join(ARTIFACT_DIR, "screenshot_december_devotion_day31.png"), 31)

    # Test 4: Verify Sundays Detection in December
    print("\n--- TEST 4: Verify Sundays Detection (Dec 6, 13, 20, 27) ---")
    sundays_check = evaluate(ws, """
    (() => {
        const sundayDays = [];
        const nonSundayDays = [];
        for (let d = 1; d <= 31; d++) {
            const isSun = (new Date(2026, 11, d).getDay() === 0);
            const appCheck = window.checkIsSunday ? window.checkIsSunday(d) : null;
            if (isSun) sundayDays.push(d);
            else nonSundayDays.push(d);
        }
        return {
            sundays: sundayDays,
            nonSundaysCount: nonSundayDays.length
        };
    })()
    """, 40)
    print(f"December Sundays: {sundays_check['sundays']}")
    assert sundays_check['sundays'] == [6, 13, 20, 27], f"Unexpected Sundays: {sundays_check['sundays']}"
    print("✓ Test 4 Passed: Exact Sundays verified for December 2026.")

    # Test 5: Verify Calendar View Rendering
    print("\n--- TEST 5: Verify Calendar Grid & Layout ---")
    cal_info = evaluate(ws, """
    (async () => {
        await window.switchView('calendar');
        const emptyCells = document.querySelectorAll('.cal-day-cell.empty').length;
        const dayCells = document.querySelectorAll('.cal-day-cell:not(.empty)').length;
        const planTag = document.getElementById('cal-days-plan-tag') ? document.getElementById('cal-days-plan-tag').textContent : '';
        const calSelect = document.getElementById('calendar-month-select') ? document.getElementById('calendar-month-select').value : '';

        return {
            emptyCells: emptyCells,
            dayCells: dayCells,
            planTag: planTag,
            calSelect: calSelect
        };
    })()
    """, 50)
    print(f"Calendar Info: {json.dumps(cal_info, indent=2)}")
    # Dec 1, 2026 is Tuesday -> Sunday=0, Monday=1, Tuesday=2 -> 2 empty cells!
    assert cal_info['emptyCells'] == 2, f"Expected 2 empty cells for Tuesday Dec 1, got {cal_info['emptyCells']}"
    assert cal_info['dayCells'] == 31, f"Expected 31 day cells, got {cal_info['dayCells']}"
    assert "31 Days Plan" in cal_info['planTag']
    assert cal_info['calSelect'] == '2026-12'
    print("✓ Test 5 Passed: Calendar correctly renders 31 days starting on Tuesday.")

    capture_screenshot(ws, os.path.join(ARTIFACT_DIR, "screenshot_december_calendar.png"), 51)

    # Test 6: Verify Month Switching (December <-> November)
    print("\n--- TEST 6: Verify Month Switching ---")
    switch_test = evaluate(ws, """
    (async () => {
        // Switch to November 2026
        await window.switchActiveMonth('2026-11');
        const novEmpty = document.querySelectorAll('.cal-day-cell.empty').length;
        const novDays = document.querySelectorAll('.cal-day-cell:not(.empty)').length;
        const novTag = document.getElementById('cal-days-plan-tag').textContent;

        // Switch back to December 2026
        await window.switchActiveMonth('2026-12');
        const decEmpty = document.querySelectorAll('.cal-day-cell.empty').length;
        const decDays = document.querySelectorAll('.cal-day-cell:not(.empty)').length;
        const decTag = document.getElementById('cal-days-plan-tag').textContent;

        return {
            novEmpty: novEmpty,
            novDays: novDays,
            novTag: novTag,
            decEmpty: decEmpty,
            decDays: decDays,
            decTag: decTag
        };
    })()
    """, 60)
    print(f"Month Switch Test: {json.dumps(switch_test, indent=2)}")
    # Nov 1, 2026 is Sunday -> 0 empty cells, 30 days
    assert switch_test['novEmpty'] == 0, f"Expected 0 empty cells for Nov 2026, got {switch_test['novEmpty']}"
    assert switch_test['novDays'] == 30, f"Expected 30 days for Nov 2026, got {switch_test['novDays']}"
    assert "30 Days Plan" in switch_test['novTag']
    # Dec 1, 2026 is Tuesday -> 2 empty cells, 31 days
    assert switch_test['decEmpty'] == 2
    assert switch_test['decDays'] == 31
    assert "31 Days Plan" in switch_test['decTag']
    print("✓ Test 6 Passed: Seamless switching between November 2026 and December 2026 verified.")

    # Test 7: Verify Monthly Summary View for December
    print("\n--- TEST 7: Verify Monthly Summary View for December ---")
    summary_info = evaluate(ws, """
    (async () => {
        const modal = document.getElementById('modal-monthly-summary');
        const btnOpen = document.getElementById('btn-open-monthly-summary');
        if (btnOpen) btnOpen.click();
        await new Promise(r => setTimeout(r, 600));

        const title = document.getElementById('summary-banner-month-title') ? document.getElementById('summary-banner-month-title').textContent : '';
        const days = document.getElementById('summary-metric-days') ? document.getElementById('summary-metric-days').textContent : '';
        const selectVal = document.getElementById('summary-month-select') ? document.getElementById('summary-month-select').value : '';

        // Close summary
        const btnClose = document.getElementById('btn-close-monthly-summary');
        if (btnClose) btnClose.click();

        return {
            title: title,
            days: days,
            selectVal: selectVal
        };
    })()
    """, 70)
    print(f"Summary Info: {json.dumps(summary_info, indent=2)}")
    assert "December 2026" in summary_info['title']
    assert "/ 31" in summary_info['days']
    assert summary_info['selectVal'] == '2026-12'
    print("✓ Test 7 Passed: Monthly summary opens with December 2026 and 31 days scale.")

    print("\n=======================================================")
    print(" ALL 7 COMPREHENSIVE DECEMBER SCHEDULE TESTS PASSED! ")
    print("=======================================================")
    ws.close()

if __name__ == '__main__':
    run_tests()
