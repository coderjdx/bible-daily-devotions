import base64
import json
import os
import time
import urllib.request
import websocket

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
    ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
    while True:
        msg = json.loads(ws.recv())
        if msg.get("method") == "Runtime.consoleAPICalled":
            p = msg.get("params", {})
            if p.get("type") == "error":
                text = " ".join(str(a.get("value", a.get("description", ""))) for a in p.get("args", []))
                console_errors.append(text)
        elif msg.get("method") == "Runtime.exceptionThrown":
            page_exceptions.append(str(msg.get("params", {}).get("exceptionDetails", {})))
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


def capture_screenshot(ws, filename):
    shot = cdp_call(ws, "Page.captureScreenshot", {"format": "png"})
    data = base64.b64decode(shot["result"]["data"])
    path = os.path.join(ARTIFACT_DIR, filename)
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
        localStorage.clear();
    })()
    """)
    cdp_call(ws, "Page.reload", {"ignoreCache": True})
    time.sleep(2.5)
    console_errors.clear()
    page_exceptions.clear()

    # =========================================================================
    # TEST 1: Registry & Dynamic Month Dropdowns Include 2027-01
    # =========================================================================
    print("\n=== TEST 1: Registry & Dynamic Month Dropdowns ===")
    t1 = evaluate(ws, """
    (async () => {
        const reg = window.bibleService.getAvailableMonths();
        const calOpts = Array.from(document.getElementById('calendar-month-select').options).map(o => o.value);
        const setOpts = Array.from(document.getElementById('setting-active-month').options).map(o => o.value);
        const sumOpts = Array.from(document.getElementById('summary-month-select').options).map(o => o.value);
        const jourOpts = Array.from(document.getElementById('journal-month-select').options).map(o => o.value);
        return {
            regKeys: reg.map(r => r.key),
            calOpts, setOpts, sumOpts, jourOpts,
            initialMonth: window.bibleService.activeMonthKey
        };
    })()
    """)
    print("T1:", json.dumps(t1, indent=2))
    assert t1["regKeys"] == ["2027-01", "2026-12", "2026-11"]
    assert t1["calOpts"] == ["2027-01", "2026-12", "2026-11"]
    assert t1["setOpts"] == ["2027-01", "2026-12", "2026-11"]
    assert t1["sumOpts"] == ["2027-01", "2026-12", "2026-11"]
    assert t1["jourOpts"] == ["all", "2027-01", "2026-12", "2026-11"]
    assert t1["initialMonth"] == "2026-12", f"On Dec 31, 2026, expected initial active month 2026-12, got {t1['initialMonth']}"

    # =========================================================================
    # TEST 2: Switch to January 2027 (Future Month Preview on Dec 31, 2026)
    # =========================================================================
    print("\n=== TEST 2: January 2027 Home Screen Preview ===")
    t2 = evaluate(ws, """
    (async () => {
        await window.switchActiveMonth('2027-01');
        window.switchView('home');
        await new Promise(r => setTimeout(r, 700));
        return {
            activeMonthKey: window.bibleService.activeMonthKey,
            daysCount: window.bibleService.schedule.daysCount,
            uniqueChapters: window.bibleService.getMonthUniqueChapterCount('2027-01'),
            monthLabel: document.getElementById('home-month-label')?.textContent,
            greetingDate: document.getElementById('home-greeting-date')?.textContent,
            heroDayTag: document.getElementById('hero-day-tag')?.textContent,
            heroScriptures: document.getElementById('hero-scriptures')?.textContent,
            heroActionText: document.getElementById('hero-action-text')?.textContent,
            loadedVerseMonths: Array.from(window.bibleService.loadedVerseMonths)
        };
    })()
    """)
    print("T2:", json.dumps(t2, indent=2))
    assert t2["activeMonthKey"] == "2027-01"
    assert t2["daysCount"] == 31 and t2["uniqueChapters"] == 99
    assert t2["monthLabel"] == "January 2027"
    assert "Day 1 of 31" in t2["heroDayTag"]
    assert "Luke 1" in t2["heroScriptures"] and "3" in t2["heroScriptures"]
    assert "Preview January Day 1" in t2["heroActionText"]
    assert "2027-01" in t2["loadedVerseMonths"]
    capture_screenshot(ws, "screenshot_jan2027_home.png")

    # =========================================================================
    # TEST 3: Hero Click Opens Day 1 & Spot-Check Rendered Passages
    # =========================================================================
    print("\n=== TEST 3: Devotion Reader Spot Checks (Days 1, 14, 20, 21, 31) ===")
    t3 = evaluate(ws, """
    (async () => {
        document.getElementById('btn-hero-action').click();
        await new Promise(r => setTimeout(r, 600));
        const day1Subtitle = document.getElementById('devotion-day-subtitle')?.textContent;
        const day1Title = document.getElementById('devotion-day-title')?.textContent;
        const day1Cards = document.querySelectorAll('#passages-container .passage-card').length;
        const day1Verses = document.querySelectorAll('#passages-container .verse-item').length;
        return { day1Subtitle, day1Title, day1Cards, day1Verses };
    })()
    """)
    print("T3 Day 1:", json.dumps(t3, indent=2))
    assert "January 2027" in t3["day1Subtitle"] and "Day 1 of 31" in t3["day1Subtitle"]
    assert t3["day1Title"] == "Fri, Jan 1"
    assert t3["day1Cards"] == 3 and t3["day1Verses"] > 100
    capture_screenshot(ws, "screenshot_jan2027_devotion_day1.png")

    t3_checks = evaluate(ws, """
    (async () => {
        const checkDays = [
            { day: 14, expectedCards: 5, expectedRef: 'Acts 19' },
            { day: 20, expectedCards: 3, expectedRef: '2 Thessalonians 1' },
            { day: 21, expectedCards: 4, expectedRef: '1 Corinthians 1' },
            { day: 31, expectedCards: 2, expectedRef: 'Romans 3' }
        ];
        const results = [];
        for (const chk of checkDays) {
            await window.renderDevotion(chk.day);
            await new Promise(r => setTimeout(r, 300));
            const cards = document.querySelectorAll('#passages-container .passage-card').length;
            const verses = document.querySelectorAll('#passages-container .verse-item').length;
            const firstRef = document.querySelector('#passages-container .passage-reference')?.textContent || '';
            const firstText = document.querySelector('#passages-container .verse-text')?.textContent || '';
            results.push({
                day: chk.day,
                cards,
                verses,
                firstRef,
                hasText: firstText.trim().length > 10,
                ok: cards === chk.expectedCards && verses > 20 && firstRef.includes(chk.expectedRef)
            });
        }
        return results;
    })()
    """)
    print("T3 Spot Checks:", json.dumps(t3_checks, indent=2))
    for r in t3_checks:
        assert r["ok"] and r["hasText"], f"Spot check failed: {r}"

    # =========================================================================
    # TEST 4: January 2027 Calendar Grid (Starts Friday = 5 leading empty cells)
    # =========================================================================
    print("\n=== TEST 4: January 2027 Calendar View ===")
    t4 = evaluate(ws, """
    (async () => {
        window.switchView('calendar');
        await new Promise(r => setTimeout(r, 400));
        const empties = document.querySelectorAll('#cal-days-grid .cal-day-cell.empty').length;
        const days = document.querySelectorAll('#cal-days-grid .cal-day-cell:not(.empty)').length;
        const futureCells = document.querySelectorAll('#cal-days-grid .cal-day-cell.future').length;
        const planTag = document.getElementById('cal-days-plan-tag')?.textContent;
        return { empties, days, futureCells, planTag };
    })()
    """)
    print("T4:", json.dumps(t4, indent=2))
    assert t4["empties"] == 5, f"Jan 1, 2027 is Friday (5 leading empty cells), got {t4['empties']}"
    assert t4["days"] == 31 and t4["futureCells"] == 31
    assert t4["planTag"] == "31 Days Plan"
    capture_screenshot(ws, "screenshot_jan2027_calendar.png")

    # Restore Dec 2026 clean state
    evaluate(ws, """
    (async () => {
        await window.switchActiveMonth('2026-12', 31);
        window.switchView('home');
    })()
    """)

    ws.close()
    assert len(console_errors) == 0, f"Console errors: {console_errors}"
    assert len(page_exceptions) == 0, f"Page exceptions: {page_exceptions}"

    print("\n" + "=" * 62)
    print(" ALL JANUARY 2027 SCHEDULE & OFFLINE VERSE TESTS PASSED! ")
    print("=" * 62)


if __name__ == "__main__":
    run_tests()
