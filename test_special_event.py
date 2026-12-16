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
    if "exceptionDetails" in res:
        raise RuntimeError(f"JS Exception: {res['exceptionDetails']}")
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
    ws = websocket.create_connection(ws_url, timeout=15)

    cdp_call(ws, "Emulation.setDeviceMetricsOverride", {
        "width": 393,
        "height": 852,
        "deviceScaleFactor": 2,
        "mobile": True
    }, 10)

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
    """, 11)

    cdp_call(ws, "Page.reload", {"ignoreCache": True}, 12)
    time.sleep(2.5)

    # Clean slate for test dates (2026-12-17 and 2026-12-13)
    evaluate(ws, """
    (async () => {
        await window.devotionStore.deleteSpecialEvent('2026-12-17');
        await window.devotionStore.deleteSpecialEvent('2026-12-13');
        await window.devotionStore.deleteSundayService('2026-12-13');
    })()
    """, 13)

    # =========================================================================
    # TEST 1: Devotion Page Displays Church Special Event Option
    # =========================================================================
    print("\n=== TEST 1: Devotion Page Shows Church Special Event Option ===")
    t1 = evaluate(ws, """
    (async () => {
        await window.switchActiveMonth('2026-12', 17);
        await window.switchView('devotion');
        await window.renderDevotion(17);
        const card = document.getElementById('devotion-special-event-card');
        const btn = document.getElementById('btn-devotion-special-event');
        const btnText = document.getElementById('btn-devotion-special-event-text')?.textContent.trim();
        const title = document.getElementById('devotion-special-event-title')?.textContent.trim();
        const cardDisplay = card ? window.getComputedStyle(card).display : null;
        return {
            todayDay: window.appState.simulatedTodayDay,
            currentDay: window.appState.currentDay,
            cardVisible: cardDisplay !== 'none' && Boolean(card),
            hasBtn: Boolean(btn),
            btnText,
            title
        };
    })()
    """, 20)
    print("Test 1:", json.dumps(t1, indent=2))
    assert t1["cardVisible"], "Special event card must be visible on today's devotion page"
    assert t1["hasBtn"] and "Add Event" in t1["btnText"], "Button must say Add Event initially"
    assert t1["title"] == "Church Special Event"

    # =========================================================================
    # TEST 2: Open Modal in Church Special Event Mode & Verify All Controls
    # =========================================================================
    print("\n=== TEST 2: Open Church Special Event Modal ===")
    t2 = evaluate(ws, """
    (async () => {
        document.getElementById('btn-devotion-special-event').click();
        await new Promise(r => setTimeout(r, 350));
        const modal = document.getElementById('modal-sunday-service');
        const badge = document.getElementById('sunday-sheet-badge')?.textContent.trim();
        const nameGroup = document.getElementById('special-event-name-group');
        const nameDisplay = nameGroup ? window.getComputedStyle(nameGroup).display : 'none';
        return {
            modalActive: modal.classList.contains('active'),
            badge,
            eventNameVisible: nameDisplay !== 'none',
            hasAttendance: Boolean(document.getElementById('sunday-attendance-toggle')),
            hasTitle: Boolean(document.getElementById('sunday-title-input')),
            hasSpeaker: Boolean(document.getElementById('sunday-speaker-input')),
            hasNotes: Boolean(document.getElementById('sunday-notes-input')),
            hasTags: Boolean(document.getElementById('sunday-tag-input')),
            hasPhotos: Boolean(document.getElementById('sunday-image-file'))
        };
    })()
    """, 30)
    print("Test 2:", json.dumps(t2, indent=2))
    assert t2["modalActive"], "Modal must open"
    assert t2["badge"] == "Church Special Event"
    assert t2["eventNameVisible"], "Event Name field must be visible in special event mode"
    assert all([t2["hasAttendance"], t2["hasTitle"], t2["hasSpeaker"], t2["hasNotes"], t2["hasTags"], t2["hasPhotos"]])

    # =========================================================================
    # TEST 3: Fill Fields, Add Tag, Upload 2 Photos, Persist Across Reload
    # =========================================================================
    print("\n=== TEST 3: Save Church Special Event with Event Name, Notes, Tags & 2 Photos ===")
    t3 = evaluate(ws, """
    (async () => {
        const nameInput = document.getElementById('special-event-name-input');
        const attToggle = document.getElementById('sunday-attendance-toggle');
        const titleInput = document.getElementById('sunday-title-input');
        const speakerInput = document.getElementById('sunday-speaker-input');
        const notesInput = document.getElementById('sunday-notes-input');
        const tagInput = document.getElementById('sunday-tag-input');
        const btnAddTag = document.getElementById('btn-add-sunday-tag');

        attToggle.checked = true;
        attToggle.dispatchEvent(new Event('change'));

        nameInput.value = 'Christmas Candlelight Service';
        nameInput.dispatchEvent(new Event('input'));

        titleInput.value = 'The Light Has Come';
        titleInput.dispatchEvent(new Event('input'));

        speakerInput.value = 'Pastor Mark Reyes';
        speakerInput.dispatchEvent(new Event('input'));

        notesInput.value = 'Powerful evening of candlelight worship and John 1:5 reflection.';
        notesInput.dispatchEvent(new Event('input'));

        tagInput.value = 'christmas';
        btnAddTag.click();

        // Upload 2 test images via DataTransfer into #sunday-image-file
        async function makePngFile(color, fname) {
            const c = document.createElement('canvas');
            c.width = 120;
            c.height = 90;
            const ctx = c.getContext('2d');
            ctx.fillStyle = color;
            ctx.fillRect(0, 0, 120, 90);
            ctx.fillStyle = '#ffffff';
            ctx.font = 'bold 16px sans-serif';
            ctx.fillText(fname, 10, 50);
            const blob = await new Promise(res => c.toBlob(res, 'image/png'));
            return new File([blob], fname, { type: 'image/png' });
        }

        const dt = new DataTransfer();
        dt.items.add(await makePngFile('#6d28d9', 'candlelight_1.png'));
        dt.items.add(await makePngFile('#d97706', 'candlelight_2.png'));
        const fileInput = document.getElementById('sunday-image-file');
        fileInput.files = dt.files;
        fileInput.dispatchEvent(new Event('change'));

        await new Promise(r => setTimeout(r, 900));
        const thumbsCount = document.querySelectorAll('#sunday-images-grid .image-preview-thumb-wrap').length;
        return { thumbsCount };
    })()
    """, 40)
    print("Test 3 upload thumbs:", t3)
    assert t3["thumbsCount"] == 2, f"Expected 2 uploaded photo thumbs, got {t3['thumbsCount']}"

    capture_screenshot(ws, os.path.join(ARTIFACT_DIR, "screenshot_modal_special_event.png"), 41)

    # Close modal via Done button, reload page, verify persistence
    evaluate(ws, "document.getElementById('btn-done-sunday-modal').click();", 42)
    time.sleep(0.5)
    cdp_call(ws, "Page.reload", {"ignoreCache": True}, 43)
    time.sleep(2.5)

    # =========================================================================
    # TEST 4: Banner Updates After Reload & IndexedDB Store Persists
    # =========================================================================
    print("\n=== TEST 4: Persistence & Updated Devotion Banner ===")
    t4 = evaluate(ws, """
    (async () => {
        await window.switchActiveMonth('2026-12', 17);
        await window.switchView('devotion');
        await window.renderDevotion(17);
        const rec = await window.devotionStore.getSpecialEvent('2026-12-17');
        const bannerTitle = document.getElementById('devotion-special-event-title')?.textContent.trim();
        const bannerPill = document.getElementById('devotion-special-event-pill')?.textContent.trim();
        const btnText = document.getElementById('btn-devotion-special-event-text')?.textContent.trim();
        const cardHasEvent = document.getElementById('devotion-special-event-card')?.classList.contains('has-event');
        return {
            recEventName: rec?.eventName,
            recAttended: rec?.attended,
            recTitle: rec?.title,
            recSpeaker: rec?.speaker,
            recTags: rec?.tags,
            recImagesLen: rec?.images?.length,
            bannerTitle,
            bannerPill,
            btnText,
            cardHasEvent
        };
    })()
    """, 50)
    print("Test 4:", json.dumps(t4, indent=2))
    assert t4["recEventName"] == "Christmas Candlelight Service"
    assert t4["recAttended"] is True
    assert t4["recImagesLen"] == 2
    assert t4["bannerTitle"] == "Christmas Candlelight Service"
    assert "Attended" in t4["bannerPill"]
    assert "Edit Event" in t4["btnText"]
    assert t4["cardHasEvent"] is True

    capture_screenshot(ws, os.path.join(ARTIFACT_DIR, "screenshot_devotion_special_event.png"), 51)

    # =========================================================================
    # TEST 5 & 6: Calendar Marking + Dual Sunday & Special Event Coexistence
    # =========================================================================
    print("\n=== TEST 5 & 6: Calendar Marker & Coexistence on Sunday (Dec 13) ===")
    t56 = evaluate(ws, """
    (async () => {
        // Also save BOTH a Sunday Service AND a Special Event on Sunday Dec 13, 2026
        await window.devotionStore.saveSundayService('2026-12-13', {
            attended: true,
            title: 'Advent Joy',
            speaker: 'Pastor Ana',
            notes: 'Sunday worship service notes.',
            tags: ['advent'],
            images: []
        });
        await window.devotionStore.saveSpecialEvent('2026-12-13', {
            eventName: 'Christmas Cantata Night',
            attended: true,
            title: 'Choir Special',
            speaker: 'Music Ministry',
            notes: 'Evening cantata program.',
            tags: ['cantata'],
            images: []
        });

        await window.switchView('calendar');
        await new Promise(r => setTimeout(r, 400));

        const cells = Array.from(document.querySelectorAll('.cal-day-cell:not(.empty)'));
        const cell17 = cells.find(c => c.querySelector('.day-num')?.textContent.trim() === '17');
        const cell13 = cells.find(c => c.querySelector('.day-num')?.textContent.trim() === '13');

        const evItems = Array.from(document.querySelectorAll('#cal-special-events-list .cal-special-event-item')).map(el => el.textContent.trim());
        const evCardVisible = window.getComputedStyle(document.getElementById('cal-special-events-card')).display !== 'none';

        return {
            c17HasClass: cell17?.classList.contains('has-special-event'),
            c17DotTitle: cell17?.querySelector('.cal-event-dot')?.getAttribute('title'),
            c17DotText: cell17?.querySelector('.cal-event-dot')?.textContent,
            c13HasChurch: Boolean(cell13?.querySelector('.cal-church-dot')),
            c13HasEvent: Boolean(cell13?.querySelector('.cal-event-dot')),
            evCardVisible,
            evItems
        };
    })()
    """, 60)
    print("Test 5 & 6:", json.dumps(t56, indent=2))
    assert t56["c17HasClass"] is True
    assert "Christmas Candlelight Service" in (t56["c17DotTitle"] or "")
    assert t56["c17DotText"] == "🌟"
    assert t56["c13HasChurch"] is True and t56["c13HasEvent"] is True, "Sunday must show BOTH church & event badges"
    assert t56["evCardVisible"] is True
    assert any("Christmas Candlelight Service" in item for item in t56["evItems"])

    capture_screenshot(ws, os.path.join(ARTIFACT_DIR, "screenshot_calendar_special_event.png"), 61)

    # =========================================================================
    # TEST 7: Journal & Gallery Integration
    # =========================================================================
    print("\n=== TEST 7: Journal Entries & Photo Gallery Integration ===")
    t7 = evaluate(ws, """
    (async () => {
        await window.switchView('journal');
        document.getElementById('journal-month-select').value = '2026-12';
        document.getElementById('journal-month-select').dispatchEvent(new Event('change'));
        await new Promise(r => setTimeout(r, 300));

        // Category: Sunday Service (shows church services & special events)
        document.getElementById('btn-journal-cat-sunday').click();
        await new Promise(r => setTimeout(r, 300));
        const specialCards = Array.from(document.querySelectorAll('.journal-entry-card.special-event-entry')).map(c => c.textContent);

        // Category: Photos Gallery
        document.getElementById('btn-journal-cat-gallery').click();
        await new Promise(r => setTimeout(r, 300));
        const galleryTiles = Array.from(document.querySelectorAll('#journal-gallery-grid .gallery-tile')).map(t => t.textContent);

        return {
            specialCardsCount: specialCards.length,
            hasCandlelightCard: specialCards.some(txt => txt.includes('Christmas Candlelight Service')),
            hasCantataCard: specialCards.some(txt => txt.includes('Christmas Cantata Night')),
            specialGalleryCount: galleryTiles.filter(txt => txt.includes('Christmas Candlelight Service')).length
        };
    })()
    """, 70)
    print("Test 7:", json.dumps(t7, indent=2))
    assert t7["hasCandlelightCard"] is True
    assert t7["hasCantataCard"] is True
    assert t7["specialGalleryCount"] == 2

    # =========================================================================
    # TEST 8: Delete Event Clears Calendar Marker Cleanly
    # =========================================================================
    print("\n=== TEST 8: Delete Special Event Cleans Calendar Marker ===")
    t8 = evaluate(ws, """
    (async () => {
        await window.openSpecialEventModal('2026-12-17');
        await new Promise(r => setTimeout(r, 200));
        document.getElementById('btn-delete-sunday-modal').click();
        await new Promise(r => setTimeout(r, 200));
        document.getElementById('btn-confirm-proceed').click();
        await new Promise(r => setTimeout(r, 400));

        // Clean up Dec 13 test records too
        await window.devotionStore.deleteSundayService('2026-12-13');
        await window.devotionStore.deleteSpecialEvent('2026-12-13');

        await window.switchView('calendar');
        await new Promise(r => setTimeout(r, 300));
        const cells = Array.from(document.querySelectorAll('.cal-day-cell:not(.empty)'));
        const cell17 = cells.find(c => c.querySelector('.day-num')?.textContent.trim() === '17');

        return {
            rec17AfterDelete: await window.devotionStore.getSpecialEvent('2026-12-17'),
            c17HasClass: cell17?.classList.contains('has-special-event'),
            c17HasDot: Boolean(cell17?.querySelector('.cal-event-dot'))
        };
    })()
    """, 80)
    print("Test 8:", json.dumps(t8, indent=2))
    assert t8["rec17AfterDelete"] is None
    assert t8["c17HasClass"] is False
    assert t8["c17HasDot"] is False

    print("\n============================================================")
    print(" ALL 8 CHURCH SPECIAL EVENT TESTS PASSED 100%! ")
    print("============================================================")
    ws.close()

if __name__ == '__main__':
    run_tests()
