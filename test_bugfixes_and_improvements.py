import base64
import json
import time
import urllib.request
import websocket

ARTIFACT_DIR = "/Users/michdeleon/.gemini/antigravity/brain/b6419480-c78f-44a4-952a-2b474ae435f1"

console_errors = []
page_exceptions = []
msg_counter = 1000


def get_ws_url():
    resp = urllib.request.urlopen("http://127.0.0.1:9222/json")
    targets = json.loads(resp.read().decode())
    for t in targets:
        if t.get("type") == "page" and "localhost:8080" in t.get("url", ""):
            return t["webSocketDebuggerUrl"]
    return targets[0]["webSocketDebuggerUrl"]


def next_id():
    global msg_counter
    msg_counter += 1
    return msg_counter


def cdp_call(ws, method, params=None):
    mid = next_id()
    ws.send(json.dumps({"id": mid, "method": method, "params": params or {}}))
    while True:
        raw = ws.recv()
        msg = json.loads(raw)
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
    if "exceptionDetails" in res.get("result", {}):
        raise RuntimeError(f"JS Exception: {res['result']['exceptionDetails']}")
    if "exceptionDetails" in res:
        raise RuntimeError(f"JS Exception: {res['exceptionDetails']}")
    return res.get("result", {}).get("result", {}).get("value")


def capture_screenshot(ws, filename):
    shot = cdp_call(ws, "Page.captureScreenshot", {"format": "png"})
    data = base64.b64decode(shot["result"]["data"])
    out_path = f"{ARTIFACT_DIR}/{filename}"
    with open(out_path, "wb") as f:
        f.write(data)
    print(f"Saved screenshot: {out_path}")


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

    # Clear old SW & caches and reset DB for a deterministic run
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

    evaluate(ws, """
    (async () => {
        if (window.devotionStore) {
            await window.devotionStore.deleteAllData();
        }
        if (window.bibleService) {
            await window.bibleService.loadMonthSchedule('2026-12');
        }
        await window.switchActiveMonth('2026-12', 17);
    })()
    """)
    time.sleep(0.5)

    console_errors.clear()
    page_exceptions.clear()

    # =========================================================================
    # TEST 1: Complete TTS Removal
    # =========================================================================
    print("\n=== TEST 1: Complete TTS Removal ===")
    t1 = evaluate(ws, """
    (async () => {
        await window.switchActiveMonth('2026-12', 1);
        window.switchView('devotion');
        await new Promise(r => setTimeout(r, 700));
        return {
            hasTtsService: typeof window.ttsService !== 'undefined',
            banner: !!document.getElementById('devotion-tts-banner'),
            player: !!document.getElementById('floating-tts-player'),
            listenBtns: document.querySelectorAll('.passage-listen-btn').length,
            rateSetting: !!document.getElementById('setting-tts-rate'),
            voiceSetting: !!document.getElementById('setting-tts-voice'),
            deleteTtsBtn: !!document.getElementById('btn-delete-tts'),
            statDataTts: !!document.getElementById('stat-data-tts'),
            hasVerses: document.querySelectorAll('.verse-item').length,
            bodyTextSample: (document.getElementById('passages-container')?.innerText || '').slice(0, 300)
        };
    })()
    """)
    print("T1:", json.dumps(t1, indent=2))
    assert not t1["hasTtsService"], "window.ttsService should be undefined"
    assert not t1["banner"], "#devotion-tts-banner should not exist"
    assert not t1["player"], "#floating-tts-player should not exist"
    assert t1["listenBtns"] == 0, "No .passage-listen-btn should exist"
    assert not t1["rateSetting"] and not t1["voiceSetting"], "TTS settings should not exist"
    assert not t1["deleteTtsBtn"] and not t1["statDataTts"], "TTS data deletion controls should not exist"
    assert t1["hasVerses"] > 10, "Devotion Day 1 verses (Daniel 7/8 etc.) must render"
    capture_screenshot(ws, "screenshot_devotion_no_tts.png")

    # =========================================================================
    # TEST 2: Bug 1 - December Mark Complete & Unmark Shows "Dec" (Not "Nov")
    # =========================================================================
    print("\n=== TEST 2: Bug 1 - Mark Complete / Unmark Shows Dec Date ===")
    t2 = evaluate(ws, """
    (async () => {
        await window.switchActiveMonth('2026-12', 17);
        window.switchView('devotion');
        await new Promise(r => setTimeout(r, 400));

        document.getElementById('btn-mark-complete').click();
        await new Promise(r => setTimeout(r, 150));
        const markModalText = document.getElementById('confirm-modal-desc').textContent;

        document.getElementById('btn-confirm-proceed').click();
        await new Promise(r => setTimeout(r, 400));

        document.getElementById('btn-unmark-complete').click();
        await new Promise(r => setTimeout(r, 150));
        const unmarkModalText = document.getElementById('confirm-modal-desc').textContent;

        document.getElementById('btn-confirm-cancel').click();
        await window.devotionStore.removeCompletion('2026-12-17');
        return { markModalText, unmarkModalText };
    })()
    """)
    print("T2:", t2)
    assert "Dec 17" in t2["markModalText"] and "Nov" not in t2["markModalText"], f"Bad mark modal text: {t2['markModalText']}"
    assert "Dec 17" in t2["unmarkModalText"] and "Nov" not in t2["unmarkModalText"], f"Bad unmark modal text: {t2['unmarkModalText']}"

    # =========================================================================
    # TEST 3: Bug 2 - Viewing Past Month (2026-11) Has Zero Future/Today False Locks
    # =========================================================================
    print("\n=== TEST 3: Bug 2 - Past Month (2026-11) Unlock & Calendar ===")
    t3 = evaluate(ws, """
    (async () => {
        await window.switchActiveMonth('2026-11');
        window.switchView('calendar');
        await new Promise(r => setTimeout(r, 400));
        const futureCells = document.querySelectorAll('#cal-days-grid .cal-day-cell.future').length;
        const todayCells = document.querySelectorAll('#cal-days-grid .cal-day-cell.today').length;
        const allDayCells = document.querySelectorAll('#cal-days-grid .cal-day-cell:not(.empty)').length;

        // Try opening Nov Day 15 and clicking Mark as Complete (should open confirm modal, NOT future lock toast)
        await window.switchActiveMonth('2026-11', 15);
        window.switchView('devotion');
        await new Promise(r => setTimeout(r, 400));
        document.getElementById('btn-mark-complete').click();
        await new Promise(r => setTimeout(r, 150));
        const modalOpen = document.getElementById('modal-confirm').classList.contains('active');
        const modalDesc = document.getElementById('confirm-modal-desc').textContent;
        document.getElementById('btn-confirm-cancel').click();

        await window.switchActiveMonth('2026-12', 17);
        return { futureCells, todayCells, allDayCells, modalOpen, modalDesc };
    })()
    """)
    print("T3:", t3)
    assert t3["allDayCells"] == 30, f"Expected 30 November cells, got {t3['allDayCells']}"
    assert t3["futureCells"] == 0, f"Past month must have 0 future cells, got {t3['futureCells']}"
    assert t3["todayCells"] == 0, f"Past month must have 0 today cells when today is Dec 2026, got {t3['todayCells']}"
    assert t3["modalOpen"] and "Nov 15" in t3["modalDesc"], f"Expected Nov 15 completion modal, got {t3['modalDesc']}"

    # =========================================================================
    # TEST 4: Bug 3 - Single-Photo Deletion in Lightbox
    # =========================================================================
    print("\n=== TEST 4: Bug 3 - Delete Only Selected Photo in Lightbox ===")
    t4 = evaluate(ws, """
    (async () => {
        const tinyPng1 = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mP8z8BQDwAEhQGAhKmMIQAAAABJRU5ErkJggg==';
        const tinyPng2 = 'data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNk+M9QDwADhgGAWjR9awAAAABJRU5ErkJggg==';
        await window.devotionStore.removeImage('2026-12-10');
        await window.devotionStore.addImage('2026-12-10', tinyPng1, 'photo1.png');
        await window.devotionStore.addImage('2026-12-10', tinyPng2, 'photo2.png');

        await window.switchActiveMonth('2026-12', 10);
        window.switchView('devotion');
        await new Promise(r => setTimeout(r, 500));

        const beforeCount = document.querySelectorAll('#devotion-images-grid .image-preview-thumb-img').length;
        const firstThumb = document.querySelector('#devotion-images-grid .image-preview-thumb-img');
        firstThumb.click();
        await new Promise(r => setTimeout(r, 150));

        const lightboxActive = document.getElementById('modal-lightbox').classList.contains('active');
        document.getElementById('btn-lightbox-delete').click();
        await new Promise(r => setTimeout(r, 150));
        document.getElementById('btn-confirm-proceed').click();
        await new Promise(r => setTimeout(r, 400));

        const remainingRec = await window.devotionStore.getImage('2026-12-10');
        const afterCount = document.querySelectorAll('#devotion-images-grid .image-preview-thumb-img').length;
        const remainingFilenames = (remainingRec && remainingRec.images || []).map(i => i.filename);
        await window.devotionStore.removeImage('2026-12-10');
        return { beforeCount, lightboxActive, afterCount, storeLen: remainingFilenames.length, remainingFilenames };
    })()
    """)
    print("T4:", t4)
    assert t4["beforeCount"] == 2, f"Expected 2 uploaded photos, got {t4['beforeCount']}"
    assert t4["lightboxActive"], "Lightbox failed to open"
    assert t4["storeLen"] == 1 and t4["afterCount"] == 1, f"Deleting 1 photo deleted {2 - t4['storeLen']} photos instead! {t4}"
    assert t4["remainingFilenames"] == ["photo2.png"], f"Expected photo2.png to remain, got {t4['remainingFilenames']}"

    # =========================================================================
    # TEST 5: Bug 4 - Local Date & Service Worker SHOW_NOTIFICATION Check
    # =========================================================================
    print("\n=== TEST 5: Bug 4 - Local Date & SW Notification Handler ===")
    t5 = evaluate(ws, """
    (async () => {
        const swText = await (await fetch('./sw.js')).text();
        const alarmText = await (await fetch('./js/alarm-service.js')).text();
        return {
            swHasShowNotif: swText.includes("event.data.type === 'SHOW_NOTIFICATION'") && swText.includes("showNotification(title, options)"),
            swCacheVersion: swText.match(/CACHE_NAME = '([^']+)'/)?.[1],
            alarmUsesLocalDate: !alarmText.includes("toISOString().split('T')[0]") && alarmText.includes("now.getFullYear()")
        };
    })()
    """)
    print("T5:", t5)
    assert t5["swHasShowNotif"], "sw.js missing SHOW_NOTIFICATION handler"
    assert t5["alarmUsesLocalDate"], "alarm-service.js still uses UTC toISOString date"

    # =========================================================================
    # TEST 6: Bug 6 & Improvement 2 - Dynamic Dropdowns & Offline Badge
    # =========================================================================
    print("\n=== TEST 6: Bug 6 & Improvement 2 - Dynamic Dropdowns & Offline Badge ===")
    t6 = evaluate(ws, """
    (async () => {
        await window.switchActiveMonth('2026-12', 17);
        window.switchView('settings');
        await new Promise(r => setTimeout(r, 300));
        const calOpts = Array.from(document.getElementById('calendar-month-select').options).map(o => o.value);
        const setOpts = Array.from(document.getElementById('setting-active-month').options).map(o => o.value);
        const sumOpts = Array.from(document.getElementById('summary-month-select').options).map(o => o.value);
        const jourOpts = Array.from(document.getElementById('journal-month-select').options).map(o => o.value);
        const offlineBadgeDec = document.getElementById('offline-badge-ready').textContent;
        const downloadProgressDec = document.getElementById('download-progress-text').textContent;
        capture_placeholder = true;
        return { calOpts, setOpts, sumOpts, jourOpts, offlineBadgeDec, downloadProgressDec };
    })()
    """)
    print("T6:", t6)
    capture_screenshot(ws, "screenshot_settings_clean.png")
    assert t6["calOpts"] == ["2027-01", "2026-12", "2026-11"], f"Unexpected calOpts: {t6['calOpts']}"
    assert t6["setOpts"] == ["2027-01", "2026-12", "2026-11"], f"Unexpected setOpts: {t6['setOpts']}"
    assert t6["sumOpts"] == ["2027-01", "2026-12", "2026-11"], f"Unexpected sumOpts: {t6['sumOpts']}"
    assert t6["jourOpts"] == ["all", "2027-01", "2026-12", "2026-11"], f"Unexpected jourOpts: {t6['jourOpts']}"
    assert "/106" in t6["offlineBadgeDec"] or "Ready (" in t6["offlineBadgeDec"], f"Unexpected Dec badge: {t6['offlineBadgeDec']}"

    # =========================================================================
    # TEST 7: Improvement 1 - Cross-Month Streak Calculation
    # =========================================================================
    print("\n=== TEST 7: Improvement 1 - Cross-Month Devotion Streak ===")
    t7 = evaluate(ws, """
    (async () => {
        await window.devotionStore.resetDevotionProgress('all');
        // Seed consecutive on-time completions spanning Nov 29, Nov 30, and Dec 1..today
        const now = new Date();
        const todayDay = (now.getFullYear() === 2026 && now.getMonth() === 11) ? now.getDate() : 31;
        const dates = ['2026-11-29', '2026-11-30'];
        for (let d = 1; d <= todayDay; d++) {
            dates.push(`2026-12-${String(d).padStart(2, '0')}`);
        }
        for (const ds of dates) {
            await window.devotionStore.setCompletion(ds, {
                completed: true,
                completedAt: ds + 'T07:00:00.000Z',
                scheduledDate: ds,
                isRecovered: false
            });
        }
        window.switchView('home');
        await window.switchActiveMonth('2026-12', todayDay);
        await new Promise(r => setTimeout(r, 400));
        return {
            expectedStreak: dates.length,
            streakText: document.getElementById('stat-streak-count').textContent,
            completedText: document.getElementById('stat-completed-count').textContent
        };
    })()
    """)
    print("T7:", t7)
    assert t7["streakText"] == str(t7["expectedStreak"]), f"Expected cross-month streak of {t7['expectedStreak']}, got {t7['streakText']}"

    # =========================================================================
    # TEST 8: Bug 5 & Improvement 3 - Cross-Month Journal + Search + Per-Month Verses
    # =========================================================================
    print("\n=== TEST 8: Bug 5 & Imp 3 & Imp 4 - Cross-Month Journal, Search, Per-Month Verses ===")
    t8 = evaluate(ws, """
    (async () => {
        await window.devotionStore.deleteAllData();

        // Seed November Day 5 note
        await window.devotionStore.saveNote('2026-11-05', 'GraceOverflows in November devotion', ['grace']);
        // Seed December Day 6 Sunday service
        await window.devotionStore.saveSundayService('2026-12-06', {
            attended: true,
            title: 'HopeAnchor Sunday Sermon',
            speaker: 'Pastor Joel',
            notes: 'Anchor of the soul',
            tags: ['hope']
        });
        // Seed December Day 17 Special Event
        await window.devotionStore.saveSpecialEvent('2026-12-17', {
            eventName: 'ChristmasRevival Night',
            attended: true,
            speaker: 'Pastor Mary',
            notes: 'Worship night reflection',
            tags: ['Christmas']
        });
        // Seed Highlight
        await window.devotionStore.saveHighlight({
            id: 'hl_test_1',
            dateStr: '2026-12-01',
            dayNum: 1,
            reference: 'Psalms 136:13',
            text: 'ShepherdLightVerseText To Him who divided the Red Sea in two.',
            color: 'gold',
            translation: 'BSB',
            updatedAt: new Date().toISOString()
        });

        await window.switchActiveMonth('2026-12', 17);
        window.switchView('journal');
        document.getElementById('journal-month-select').value = 'all';
        document.getElementById('journal-month-select').dispatchEvent(new Event('change'));
        await new Promise(r => setTimeout(r, 500));

        const cardsAll = Array.from(document.querySelectorAll('#journal-entries-list .journal-entry-card')).map(c => c.innerText);
        const novCard = cardsAll.find(t => t.includes('Nov 5'));

        // Search for ChristmasRevival
        const searchInp = document.getElementById('journal-search-input');
        searchInp.value = 'ChristmasRevival';
        searchInp.dispatchEvent(new Event('input'));
        await new Promise(r => setTimeout(r, 300));
        const filteredCardsCount = document.querySelectorAll('#journal-entries-list .journal-entry-card').length;
        const filteredFirstText = document.querySelector('#journal-entries-list .journal-entry-card')?.innerText || '';

        // Search highlights
        document.getElementById('btn-journal-cat-highlights').click();
        await new Promise(r => setTimeout(r, 250));
        searchInp.value = 'ShepherdLightVerseText';
        searchInp.dispatchEvent(new Event('input'));
        await new Promise(r => setTimeout(r, 250));
        const hlCountMatched = document.querySelectorAll('#journal-highlights-list .journal-highlight-card').length;

        searchInp.value = 'NoMatchXYZ999';
        searchInp.dispatchEvent(new Event('input'));
        await new Promise(r => setTimeout(r, 250));
        const hlCountUnmatched = document.querySelectorAll('#journal-highlights-list .journal-highlight-card').length;

        // Clear search and return to All Entries
        document.getElementById('btn-clear-journal-search').click();
        document.getElementById('btn-journal-cat-all').click();
        await new Promise(r => setTimeout(r, 350));

        return {
            novCardScriptureOk: !!novCard && !novCard.includes('1 John 5') && !novCard.includes('Daniel 12'),
            novCardSnippet: (novCard || '').slice(0, 140),
            filteredCardsCount,
            filteredFirstText: filteredFirstText.slice(0, 120),
            hlCountMatched,
            hlCountUnmatched,
            loadedVerseMonths: Array.from(window.bibleService.loadedVerseMonths)
        };
    })()
    """)
    print("T8a:", json.dumps(t8, indent=2))
    assert t8["novCardScriptureOk"], f"Nov 5 entry in cross-month journal had wrong scripture: {t8['novCardSnippet']}"
    assert t8["filteredCardsCount"] == 1 and "ChristmasRevival" in t8["filteredFirstText"], f"Journal search failed: {t8}"
    assert t8["hlCountMatched"] == 1 and t8["hlCountUnmatched"] == 0, f"Highlight search failed: {t8}"

    # Filter screenshot showing search working on journal
    evaluate(ws, """
    (async () => {
        const searchInp = document.getElementById('journal-search-input');
        searchInp.value = 'Grace';
        searchInp.dispatchEvent(new Event('input'));
        await new Promise(r => setTimeout(r, 300));
    })()
    """)
    capture_screenshot(ws, "screenshot_journal_search.png")

    # Test Go to Devotion from Nov 5 journal card switches activeMonthKey to 2026-11 and loads 2026-11 verses
    t8b = evaluate(ws, """
    (async () => {
        document.getElementById('btn-clear-journal-search').click();
        await new Promise(r => setTimeout(r, 300));
        const cards = Array.from(document.querySelectorAll('#journal-entries-list .journal-entry-card'));
        const novCard = cards.find(c => c.innerText.includes('Nov 5'));
        novCard.click();
        await new Promise(r => setTimeout(r, 200));
        document.getElementById('btn-journal-panel-goto').click();
        await new Promise(r => setTimeout(r, 800));
        return {
            activeMonthKey: window.bibleService.activeMonthKey,
            subtitle: document.getElementById('devotion-day-subtitle')?.textContent,
            versesRendered: document.querySelectorAll('.verse-item').length,
            loadedVerseMonths: Array.from(window.bibleService.loadedVerseMonths)
        };
    })()
    """)
    print("T8b:", t8b)
    assert t8b["activeMonthKey"] == "2026-11", f"Expected goto to switch month to 2026-11, got {t8b['activeMonthKey']}"
    assert t8b["versesRendered"] > 5, "Expected Nov Day 5 verses to render from 2026-11 bundle"
    assert "2026-11" in t8b["loadedVerseMonths"] and "2026-12" in t8b["loadedVerseMonths"], f"Both verse bundles should load dynamically: {t8b['loadedVerseMonths']}"

    # Final cleanup so browser state is clean
    evaluate(ws, """
    (async () => {
        await window.devotionStore.deleteAllData();
        await window.switchActiveMonth('2026-12', 17);
        window.switchView('home');
    })()
    """)

    ws.close()
    assert len(console_errors) == 0, f"Console errors encountered: {console_errors}"
    assert len(page_exceptions) == 0, f"Page exceptions encountered: {page_exceptions}"
    print("\nALL BUG FIXES, IMPROVEMENTS & TTS REMOVAL TESTS PASSED (0 console errors, 0 exceptions)!")


if __name__ == "__main__":
    run_tests()
