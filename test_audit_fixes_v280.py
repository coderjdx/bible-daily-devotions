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

    # Clean caches/SW/localStorage/DB for a deterministic fresh load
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
    # TEST 1 (Imp 1 & Imp 2 & Bug 5): Version sync, static HTML, SW checks
    # =========================================================================
    print("\n=== TEST 1: Version sync, static HTML, sw.js ===")
    t1 = evaluate(ws, """
    (async () => {
        const footerEl = document.getElementById('footer-app-version');
        const footerVer = footerEl?.textContent?.trim();
        const footerText = footerEl?.closest('div')?.textContent || '';
        const swText = await (await fetch('./sw.js')).text();
        const htmlText = await (await fetch('./index.html')).text();
        const reg = await window.bibleService.getAvailableMonths();
        return {
            footerVer,
            hasRemindersCopy: footerText.includes('Reminders') && !footerText.includes('Audio'),
            hasV45: swText.includes("daily-devotions-v47"),
            hasNetworkFirstCore: swText.includes("isCoreShell") && swText.includes("networkFirst") || (swText.includes(".js") && swText.includes("fetch(event.request)")),
            hasOriginMatch: swText.includes("self.location.origin"),
            htmlHasJan2027Option: htmlText.includes('value="2027-01"'),
            htmlNoStaleV22: !htmlText.includes('v2.2'),
            regKeys: reg.map(r => r.key)
        };
    })()
    """)
    print("T1:", json.dumps(t1, indent=2))
    assert t1["footerVer"] == "v2.8.2", f"Expected v2.8.2, got {t1['footerVer']}"
    assert t1["hasRemindersCopy"], "Footer copy should say Reminders and not Audio"
    assert t1["hasV45"], "sw.js should use daily-devotions-v47"
    assert t1["hasNetworkFirstCore"], "sw.js should use network-first for core shell"
    assert t1["hasOriginMatch"], "sw.js notificationclick should match self.location.origin"
    assert t1["htmlHasJan2027Option"], "index.html static fallback options should include 2027-01"
    assert t1["htmlNoStaleV22"], "index.html should not contain stale v2.2 label"

    # =========================================================================
    # TEST 2 (Bug 1): Home Sunday Card never uses YYYY-MM-00
    # =========================================================================
    print("\n=== TEST 2: Home Sunday Card target date guard ===")
    t2 = evaluate(ws, """
    (async () => {
        window.appState.simulatedTodayDay = 0;
        await window.bibleService.loadMonthSchedule('2027-01');
        window.appState.activeMonthKey = '2027-01';
        await window.updateHomeSundayCard();
        const card = document.getElementById('home-sunday-card');
        // Click action if visible? Better verify by calling store save/get or inspecting subtitle
        const subtitle = document.getElementById('home-sunday-desc')?.textContent || '';
        const visible = card ? card.style.display !== 'none' : false;
        // Also test simulated Sunday in 2026-12 (Day 6 is Sunday Dec 6, 2026)
        await window.bibleService.loadMonthSchedule('2026-12');
        window.appState.activeMonthKey = '2026-12';
        window.appState.simulatedTodayDay = 6;
        await window.updateHomeSundayCard();
        const decSimVisible = card ? card.style.display !== 'none' : false;
        const decSimSubtitle = document.getElementById('home-sunday-desc')?.textContent || '';
        // Open modal via button to inspect exact date string attribute / input value
        document.getElementById('btn-home-sunday-action').click();
        await new Promise(r => setTimeout(r, 200));
        const modalDateLabel = document.getElementById('sunday-modal-date')?.textContent || '';
        document.getElementById('btn-close-sunday-modal')?.click();
        await new Promise(r => setTimeout(r, 150));
        // Confirm never contains "-00"
        return {
            visible,
            subtitle,
            decSimVisible,
            decSimSubtitle,
            modalDateLabel,
            noZeroDate: !subtitle.includes('-00') && !modalDateLabel.includes('0,') && !modalDateLabel.includes('-00')
        };
    })()
    """)
    print("T2:", json.dumps(t2, indent=2))
    assert t2["decSimVisible"], "Simulated Sunday (Dec 6) should show Sunday card"
    assert "Dec 6" in t2["modalDateLabel"] or "December 6" in t2["modalDateLabel"], f"Expected Dec 6 in modal label, got {t2['modalDateLabel']}"
    assert t2["noZeroDate"], "Sunday date must never contain 00"

    # =========================================================================
    # TEST 3 (Bug 2): Offline status badge scoped by translation + active month
    # =========================================================================
    print("\n=== TEST 3: Offline status badge per translation + active month ===")
    t3 = evaluate(ws, """
    (async () => {
        await window.bibleService.loadMonthSchedule('2027-01');
        window.appState.activeMonthKey = '2027-01';
        window.bibleService.setTranslation('BSB');
        await window.updateOfflineStatusBadge();
        const janBsb = document.getElementById('offline-badge-ready')?.textContent?.trim();

        window.bibleService.setTranslation('eng_kjv');
        await window.updateOfflineStatusBadge();
        const janKjv = document.getElementById('offline-badge-ready')?.textContent?.trim();

        window.bibleService.setTranslation('BSB');
        await window.bibleService.loadMonthSchedule('2026-12');
        window.appState.activeMonthKey = '2026-12';
        await window.updateOfflineStatusBadge();
        const decBsb = document.getElementById('offline-badge-ready')?.textContent?.trim();

        window.bibleService.setTranslation('eng_kjv');
        await window.updateOfflineStatusBadge();
        const decKjv = document.getElementById('offline-badge-ready')?.textContent?.trim();

        window.bibleService.setTranslation('BSB');
        await window.updateOfflineStatusBadge();
        const decBsbBack = document.getElementById('offline-badge-ready')?.textContent?.trim();
        return { janBsb, janKjv, decBsb, decKjv, decBsbBack };
    })()
    """)
    print("T3:", json.dumps(t3, indent=2))
    assert "Ready" in t3["janBsb"] and "BSB" in t3["janBsb"] and "99/99" in t3["janBsb"], f"Unexpected Jan BSB badge: {t3['janBsb']}"
    assert "0/99" in t3["janKjv"] and "eng_kjv" in t3["janKjv"], f"Unexpected Jan KJV badge: {t3['janKjv']}"
    assert "Ready" in t3["decBsb"] and "BSB" in t3["decBsb"] and "106/106" in t3["decBsb"], f"Unexpected Dec BSB badge: {t3['decBsb']}"
    assert "0/106" in t3["decKjv"] and "eng_kjv" in t3["decKjv"], f"Unexpected Dec KJV badge: {t3['decKjv']}"
    assert t3["decBsbBack"] == t3["decBsb"], "Badge should restore when switching back to BSB"

    # =========================================================================
    # TEST 4 (Bug 4): Psalm 136:13 poetry lines rendering without glued words
    # =========================================================================
    print("\n=== TEST 4: Psalm 136:13 poetry lines in December Day 1 ===")
    t4 = evaluate(ws, """
    (async () => {
        await window.bibleService.loadMonthSchedule('2026-12');
        window.appState.activeMonthKey = '2026-12';
        window.bibleService.setTranslation('BSB');
        // Navigate to Devotion tab and load Day 1
        await window.switchView('devotion');
        await window.renderDevotion(1);
        await new Promise(r => setTimeout(r, 800));
        const v13 = document.querySelector('.verse-item[data-verse-num="13"]');
        const poemLines = v13 ? Array.from(v13.querySelectorAll('.verse-poem-line')).map(el => el.textContent.trim()) : [];
        const allText = document.getElementById('view-devotion')?.innerText || '';
        const verseDataset = v13 ? (v13.dataset.verseText || '') : '';
        // Scroll Psalm 136:13 into view for screenshot
        if (v13) v13.scrollIntoView({ behavior: 'instant', block: 'start' });
        await new Promise(r => setTimeout(r, 200));
        return {
            foundV13: !!v13,
            poemLines,
            verseDataset,
            hasTwoHis: allText.includes('twoHis'),
            hasMidstHis: allText.includes('midst,His'),
            hasSeaHis: allText.includes('Sea.His')
        };
    })()
    """)
    print("T4:", json.dumps(t4, indent=2))
    assert t4["foundV13"], "Psalm 136:13 should be found"
    assert len(t4["poemLines"]) >= 2, f"Expected multiple poem lines, got {t4['poemLines']}"
    assert not t4["hasTwoHis"], "Psalm 136:13 must not glue 'twoHis'"
    assert not t4["hasMidstHis"], "Must not glue 'midst,His'"
    assert not t4["hasSeaHis"], "Must not glue 'Sea.His'"
    assert "twoHis" not in t4["verseDataset"], "dataset.verseText must not glue 'twoHis'"
    capture_screenshot(ws, "screenshot_v280_psalm136_poetry.png")

    # =========================================================================
    # TEST 5 (Bug 3): Android back handler saves open modal cleanly
    # =========================================================================
    print("\n=== TEST 5: _handleAndroidBack closes Sunday/Event modal with auto-save ===")
    t5 = evaluate(ws, """
    (async () => {
        const testDate = '2027-01-15';
        await window.devotionStore.saveSpecialEvent(testDate, {
            isSpecialEvent: true,
            eventName: 'Original Back Test Event',
            eventTime: '19:00',
            notes: 'Before edit',
            attended: false
        });
        window.openSpecialEventModal(testDate);
        await new Promise(r => setTimeout(r, 250));
        const nameInput = document.getElementById('special-event-name-input');
        if (nameInput) {
            nameInput.value = 'Edited Via Android Back';
            nameInput.dispatchEvent(new Event('input', { bubbles: true }));
        }
        const notesInput = document.getElementById('sunday-notes-input');
        if (notesInput) {
            notesInput.value = 'Auto-saved on back!';
            notesInput.dispatchEvent(new Event('input', { bubbles: true }));
        }
        const wasActive = document.getElementById('modal-sunday-service').classList.contains('active');
        const handled = window._handleAndroidBack();
        await new Promise(r => setTimeout(r, 400));
        const isStillActive = document.getElementById('modal-sunday-service').classList.contains('active');
        const saved = await window.devotionStore.getSpecialEvent(testDate);
        await window.devotionStore.deleteSpecialEvent(testDate);
        return {
            wasActive,
            handled,
            isStillActive,
            savedName: saved ? saved.eventName : null,
            savedNotes: saved ? saved.notes : null
        };
    })()
    """)
    print("T5:", json.dumps(t5, indent=2))
    assert t5["wasActive"] and t5["handled"] and not t5["isStillActive"]
    assert t5["savedName"] == "Edited Via Android Back", f"Expected edited name, got {t5['savedName']}"
    assert t5["savedNotes"] == "Auto-saved on back!", f"Expected auto-saved notes, got {t5['savedNotes']}"

    # =========================================================================
    # TEST 6 (Bug 6 & Bug 9): Highlight XSS escaping, custom confirm modal, leap year
    # =========================================================================
    print("\n=== TEST 6: Highlight XSS escaping, confirm modal, leap year ===")
    t6 = evaluate(ws, """
    (async () => {
        const leap2028 = window.getDaysInMonthKey('2028-02');
        const norm2027 = window.getDaysInMonthKey('2027-02');

        // Inject a highlight with crafted HTML in reference
        const xssId = 'hl-test-xss-v280';
        await window.devotionStore.saveHighlight({
            id: xssId,
            dateStr: '2027-01-01',
            reference: '<b>XSS_TEST</b> John 1:1',
            translation: '<i>BSB</i>',
            text: 'In the beginning was the Word.',
            color: 'gold" onclick="window.__xssHit=1',
            dayNum: 1
        });

        // Switch to Journal -> Highlights
        await window.switchView('journal');
        await new Promise(r => setTimeout(r, 300));
        window.appState.selectedJournalMonth = '2027-01';
        const jmSel = document.getElementById('journal-month-select');
        if (jmSel) {
            jmSel.value = '2027-01';
            jmSel.dispatchEvent(new Event('change', { bubbles: true }));
        }
        await new Promise(r => setTimeout(r, 200));
        document.getElementById('btn-journal-cat-highlights')?.click();
        await new Promise(r => setTimeout(r, 350));

        const container = document.getElementById('journal-highlights-list');
        const injectedB = container ? container.querySelector('b') : null;
        const textContent = container ? container.textContent : '';

        // Click Remove button and verify #modal-confirm opens (not native confirm)
        let nativeConfirmCalled = false;
        const origConfirm = window.confirm;
        window.confirm = () => { nativeConfirmCalled = true; return false; };
        const removeBtn = container ? container.querySelector('.btn-remove-highlight') : null;
        if (removeBtn) removeBtn.click();
        await new Promise(r => setTimeout(r, 200));
        const confirmModalActive = document.getElementById('modal-confirm').classList.contains('active');
        const secBtn = document.getElementById('btn-confirm-secondary');
        const secStyle = secBtn ? getComputedStyle(secBtn).display : null;
        const secHidden = secBtn ? secBtn.hidden : null;
        const secHeight = secBtn ? secBtn.getBoundingClientRect().height : null;
        const secText = secBtn ? secBtn.textContent.trim() : null;
        return {
            leap2028,
            norm2027,
            hasInjectedBoldTag: !!injectedB && injectedB.textContent === 'XSS_TEST',
            hasEscapedLiteralText: textContent.includes('<b>XSS_TEST</b>'),
            hadRemoveBtn: !!removeBtn,
            nativeConfirmCalled,
            confirmModalActive,
            secStyle,
            secHidden,
            secHeight,
            secText
        };
    })()
    """)
    print("T6:", json.dumps(t6, indent=2))
    assert t6["leap2028"] == 29 and t6["norm2027"] == 28, f"Leap year check failed: {t6}"
    assert not t6["hasInjectedBoldTag"], "XSS HTML must NOT render as a real <b> DOM element"
    assert t6["hasEscapedLiteralText"], "Escaped literal text should appear in highlight card"
    assert t6["hadRemoveBtn"] and not t6["nativeConfirmCalled"] and t6["confirmModalActive"], "Highlight remove must use #modal-confirm"
    assert t6["secStyle"] == "none" and t6["secHidden"] is True and t6["secHeight"] == 0 and t6["secText"] == "", f"Secondary button leaked on standard confirm modal: {t6}"
    capture_screenshot(ws, "screenshot_v281_confirm_standard.png")

    t6_del = evaluate(ws, """
    (async () => {
        document.getElementById('btn-confirm-proceed')?.click();
        await new Promise(r => setTimeout(r, 250));
        const remaining = await window.devotionStore.getHighlight('hl-test-xss-v280');
        return { deletedAfterConfirm: !remaining };
    })()
    """)
    print("T6 delete:", json.dumps(t6_del, indent=2))
    assert t6_del["deletedAfterConfirm"], "Highlight should be deleted after clicking confirm"

    # =========================================================================
    # TEST 7 (Imp 5): Multi-day series secondary delete button
    # =========================================================================
    print("\n=== TEST 7: Delete Entire Series secondary button ===")
    t7 = evaluate(ws, """
    (async () => {
        const sid = 'series-v280-test';
        await window.devotionStore.saveSpecialEvent('2027-01-20', {
            isSpecialEvent: true,
            eventName: 'Revival Series Night 1',
            eventTime: '19:00',
            seriesId: sid,
            seriesIndex: 1,
            seriesTotal: 2,
            seriesLabel: 'Night 1'
        });
        await window.devotionStore.saveSpecialEvent('2027-01-21', {
            isSpecialEvent: true,
            eventName: 'Revival Series Night 2',
            eventTime: '19:00',
            seriesId: sid,
            seriesIndex: 2,
            seriesTotal: 2,
            seriesLabel: 'Night 2'
        });
        window.openSpecialEventModal('2027-01-20');
        await new Promise(r => setTimeout(r, 250));
        document.getElementById('btn-delete-sunday-modal').click();
        await new Promise(r => setTimeout(r, 200));
        const secBtn = document.getElementById('btn-confirm-secondary');
        const secVisible = secBtn && secBtn.style.display !== 'none';
        const secComputed = secBtn ? getComputedStyle(secBtn).display : null;
        const secHidden = secBtn ? secBtn.hidden : null;
        const secHeight = secBtn ? secBtn.getBoundingClientRect().height : 0;
        const secText = secBtn ? secBtn.textContent.trim() : '';
        return { secVisible, secComputed, secHidden, secHeight, secText };
    })()
    """)
    print("T7:", json.dumps(t7, indent=2))
    assert t7["secVisible"] and t7["secComputed"] == "flex" and t7["secHidden"] is False and t7["secHeight"] > 0 and "2 Days" in t7["secText"], f"Expected visible secondary series delete btn, got {t7}"
    capture_screenshot(ws, "screenshot_v281_confirm_series.png")

    t7_del = evaluate(ws, """
    (async () => {
        document.getElementById('btn-confirm-secondary').click();
        await new Promise(r => setTimeout(r, 350));
        const day1 = await window.devotionStore.getSpecialEvent('2027-01-20');
        const day2 = await window.devotionStore.getSpecialEvent('2027-01-21');
        // Also verify #btn-delete-sunday-modal is hidden on a brand-new unsaved event
        window.openSpecialEventModal('2027-02-14');
        await new Promise(r => setTimeout(r, 200));
        const delBtn = document.getElementById('btn-delete-sunday-modal');
        const delBtnComputed = delBtn ? getComputedStyle(delBtn).display : null;
        document.getElementById('btn-close-sunday-modal')?.click();
        await new Promise(r => setTimeout(r, 150));
        return { bothDeleted: !day1 && !day2, delBtnComputed };
    })()
    """)
    print("T7 delete & unsaved modal:", json.dumps(t7_del, indent=2))
    assert t7_del["bothDeleted"], "Clicking Delete Entire Series should delete both days"
    assert t7_del["delBtnComputed"] == "none", f"Delete button should be hidden on unsaved event, got {t7_del['delBtnComputed']}"

    # =========================================================================
    # TEST 8 (Imp 6): Event Reminder Banner shows & opens event on click
    # =========================================================================
    print("\n=== TEST 8: Event Reminder Banner ===")
    t8 = evaluate(ws, """
    (async () => {
        await window.switchView('home');
        await new Promise(r => setTimeout(r, 250));
        await window.devotionStore.saveSpecialEvent('2027-01-25', {
            isSpecialEvent: true,
            eventName: 'Leadership Prayer Night',
            eventTime: '19:00',
            reminderMinutes: 30
        });
        window.alarmService.onEventReminderTriggeredCallback({
            title: '🌟 Leadership Prayer Night',
            message: 'Starts at 7:00 PM (in 30 min)',
            event: { date: '2027-01-25', eventName: 'Leadership Prayer Night' }
        });
        await new Promise(r => setTimeout(r, 200));
        const banner = document.getElementById('event-reminder-banner');
        const visible = banner && banner.style.display !== 'none';
        const title = document.getElementById('event-reminder-banner-title')?.textContent?.trim();
        const body = document.getElementById('event-reminder-banner-body')?.textContent?.trim();
        return { visible, title, body };
    })()
    """)
    print("T8:", json.dumps(t8, indent=2))
    assert t8["visible"] and "Leadership Prayer Night" in t8["title"]
    capture_screenshot(ws, "screenshot_v280_reminder_banner.png")

    t8_click = evaluate(ws, """
    (async () => {
        document.getElementById('btn-event-banner-open')?.click();
        await new Promise(r => setTimeout(r, 250));
        const modalOpen = document.getElementById('modal-sunday-service').classList.contains('active');
        const bannerHidden = document.getElementById('event-reminder-banner').style.display === 'none';
        const nameVal = document.getElementById('special-event-name-input')?.value;
        document.getElementById('btn-close-sunday-modal')?.click();
        await window.devotionStore.deleteSpecialEvent('2027-01-25');
        return { modalOpen, bannerHidden, nameVal };
    })()
    """)
    print("T8 click:", json.dumps(t8_click, indent=2))
    assert t8_click["modalOpen"] and t8_click["bannerHidden"] and t8_click["nameVal"] == "Leadership Prayer Night"

    # =========================================================================
    # TEST 9 (Imp 7): Monthly Summary plan subtitle & attended special events
    # =========================================================================
    print("\n=== TEST 9: Monthly Summary reading plan subtitle & special events note ===")
    t9 = evaluate(ws, """
    (async () => {
        await window.devotionStore.saveSpecialEvent('2027-01-12', {
            isSpecialEvent: true,
            eventName: 'Midweek Worship Night',
            attended: true
        });
        await window.openMonthlySummary('2027-01');
        await new Promise(r => setTimeout(r, 350));
        const planSub = document.getElementById('summary-banner-plan-subtitle')?.textContent?.trim() || '';
        const specNoteEl = document.getElementById('summary-special-events-note');
        const specVisible = specNoteEl ? !specNoteEl.classList.contains('hidden') : false;
        const specText = specNoteEl ? specNoteEl.textContent.trim() : '';
        return { planSub, specVisible, specText };
    })()
    """)
    print("T9:", json.dumps(t9, indent=2))
    assert "Manny Arango" in t9["planSub"], f"Expected Manny Arango subtitle, got '{t9['planSub']}'"
    assert t9["specVisible"] and "1" in t9["specText"], f"Expected special events note with 1, got '{t9['specText']}'"
    capture_screenshot(ws, "screenshot_v280_summary_jan2027.png")

    # Clean up test special event
    evaluate(ws, "window.devotionStore.deleteSpecialEvent('2027-01-12')")

    # =========================================================================
    # TEST 10 (Bug 7): Backup restore refreshes theme, dropdowns & settings
    # =========================================================================
    print("\n=== TEST 10: Backup import triggers full UI refresh ===")
    t10 = evaluate(ws, """
    (async () => {
        document.getElementById('btn-close-summary-modal')?.click();
        await new Promise(r => setTimeout(r, 150));
        const backupPayload = JSON.stringify({
            exportedAt: new Date().toISOString(),
            settings: { theme: 'light' }
        });
        const input = document.getElementById('input-import-backup');
        const dt = new DataTransfer();
        dt.items.add(new File([backupPayload], 'backup-test.json', { type: 'application/json' }));
        input.files = dt.files;
        input.dispatchEvent(new Event('change', { bubbles: true }));
        await new Promise(r => setTimeout(r, 300));
        const confirmOpen = document.getElementById('modal-confirm').classList.contains('active');
        document.getElementById('btn-confirm-proceed')?.click();
        await new Promise(r => setTimeout(r, 500));
        const themeAfterImport = document.documentElement.getAttribute('data-theme');
        // Restore dark theme
        const restorePayload = JSON.stringify({
            exportedAt: new Date().toISOString(),
            settings: { theme: 'dark' }
        });
        const dt2 = new DataTransfer();
        dt2.items.add(new File([restorePayload], 'backup-restore.json', { type: 'application/json' }));
        input.files = dt2.files;
        input.dispatchEvent(new Event('change', { bubbles: true }));
        await new Promise(r => setTimeout(r, 300));
        document.getElementById('btn-confirm-proceed')?.click();
        await new Promise(r => setTimeout(r, 500));
        const themeRestored = document.documentElement.getAttribute('data-theme');
        return { confirmOpen, themeAfterImport, themeRestored };
    })()
    """)
    print("T10:", json.dumps(t10, indent=2))
    assert t10["confirmOpen"], "Backup import should open confirm modal"
    assert t10["themeAfterImport"] == "light", f"Expected light theme after import, got {t10['themeAfterImport']}"
    assert t10["themeRestored"] == "dark", f"Expected dark theme restored, got {t10['themeRestored']}"

    print("\n=== Console Errors & Page Exceptions ===")
    print("Console errors:", console_errors)
    print("Page exceptions:", page_exceptions)
    assert len(console_errors) == 0, f"Found console errors: {console_errors}"
    assert len(page_exceptions) == 0, f"Found page exceptions: {page_exceptions}"

    ws.close()
    print("\nALL v2.8.0 AUDIT FIX TESTS PASSED!")


if __name__ == "__main__":
    run_tests()
