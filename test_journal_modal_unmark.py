import base64
import json
import os
import time
import urllib.request
import websocket

ARTIFACT_DIR = "/Users/michdeleon/.gemini/antigravity/brain/b6419480-c78f-44a4-952a-2b474ae435f1"

console_errors = []
page_exceptions = []
msg_seq = 200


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

    # Determine real today dynamically (expected 2027-01-02)
    today_info = evaluate(ws, """
    (async () => {
        const now = new Date();
        const y = now.getFullYear();
        const m = String(now.getMonth() + 1).padStart(2, '0');
        const d = now.getDate();
        const mKey = `${y}-${m}`;
        const todayStr = `${y}-${m}-${String(d).padStart(2, '0')}`;
        const pastDay = d > 1 ? d - 1 : 1;
        const pastStr = d > 1 ? `${y}-${m}-${String(pastDay).padStart(2, '0')}` : '2026-12-31';
        await window.bibleService.loadMonthSchedule(mKey);
        window.appState.activeMonthKey = mKey;
        await window.devotionStore.setCompletion(todayStr, {
            completed: true,
            completedAt: new Date().toISOString(),
            scheduledDate: todayStr,
            isRecovered: false
        });
        await window.devotionStore.saveNote(todayStr, 'Today reflection before unlock', ['faith']);
        await window.devotionStore.setCompletion(pastStr, {
            completed: true,
            completedAt: new Date().toISOString(),
            scheduledDate: pastStr,
            isRecovered: true
        });
        await window.devotionStore.saveNote(pastStr, 'Past day reflection', ['grace']);
        return { mKey, todayDay: d, todayStr, pastDay, pastStr };
    })()
    """)
    print("Setup:", json.dumps(today_info, indent=2))

    # =========================================================================
    # TEST 1: Current Day Completed -> Floating Journal Modal Shows Unmark Btn
    # =========================================================================
    print("\n=== TEST 1: Current day locked in #modal-devotion-journal ===")
    t1 = evaluate(ws, f"""
    (async () => {{
        window.switchView('devotion');
        await window.renderDevotion({today_info['todayDay']});
        document.getElementById('btn-floating-notepad')?.click();
        await new Promise(r => setTimeout(r, 350));
        const modal = document.getElementById('modal-devotion-journal');
        const notice = document.getElementById('journal-locked-notice');
        const btn = document.getElementById('btn-journal-modal-unmark');
        const input = document.getElementById('devotion-notes-input');
        const soapInput = document.getElementById('soap-observation-input');
        return {{
            modalActive: modal.classList.contains('active'),
            noticeDisplay: getComputedStyle(notice).display,
            noticeText: document.getElementById('journal-locked-notice-text')?.textContent?.trim(),
            btnHidden: btn.hidden,
            btnDisplay: getComputedStyle(btn).display,
            btnHeight: btn.getBoundingClientRect().height,
            btnText: btn.textContent.trim(),
            textareaDisabled: input.disabled,
            soapDisabled: soapInput ? soapInput.disabled : null
        }};
    }})()
    """)
    print("T1:", json.dumps(t1, indent=2))
    assert t1["modalActive"] and t1["noticeDisplay"] == "flex"
    assert t1["btnHidden"] is False and t1["btnDisplay"] != "none" and t1["btnHeight"] > 0
    assert "Mark Day as Incomplete" in t1["btnText"]
    assert t1["textareaDisabled"] is True
    capture_screenshot(ws, "screenshot_v282_journal_modal_today_locked.png")

    # Click #btn-journal-modal-unmark -> verify confirm modal on top with NO secondary btn
    t1_confirm = evaluate(ws, """
    (async () => {
        document.getElementById('btn-journal-modal-unmark').click();
        await new Promise(r => setTimeout(r, 250));
        const confirm = document.getElementById('modal-confirm');
        const secBtn = document.getElementById('btn-confirm-secondary');
        return {
            confirmActive: confirm.classList.contains('active'),
            confirmZ: parseInt(getComputedStyle(confirm).zIndex, 10) || 0,
            confirmTitle: document.getElementById('confirm-modal-title')?.textContent?.trim(),
            secDisplay: getComputedStyle(secBtn).display,
            secHidden: secBtn.hidden
        };
    })()
    """)
    print("T1 confirm:", json.dumps(t1_confirm, indent=2))
    assert t1_confirm["confirmActive"] and t1_confirm["confirmZ"] >= 1200
    assert t1_confirm["secDisplay"] == "none" and t1_confirm["secHidden"] is True

    # Confirm unmark -> modal stays open, unlocked, editable & savable
    t1_unlock = evaluate(ws, f"""
    (async () => {{
        document.getElementById('btn-confirm-proceed').click();
        await new Promise(r => setTimeout(r, 450));
        const modal = document.getElementById('modal-devotion-journal');
        const notice = document.getElementById('journal-locked-notice');
        const input = document.getElementById('devotion-notes-input');
        const comp = await window.devotionStore.getCompletion('{today_info['todayStr']}');
        input.value = 'Today reflection after unlock edit!';
        input.dispatchEvent(new Event('input', {{ bubbles: true }}));
        await new Promise(r => setTimeout(r, 850));
        const saved = await window.devotionStore.getNoteRecord('{today_info['todayStr']}');
        return {{
            modalStillOpen: modal.classList.contains('active'),
            noticeDisplay: getComputedStyle(notice).display,
            textareaDisabled: input.disabled,
            compRemoved: !comp || !comp.completed,
            savedNote: saved ? saved.note : ''
        }};
    }})()
    """)
    print("T1 unlock:", json.dumps(t1_unlock, indent=2))
    assert t1_unlock["modalStillOpen"] and t1_unlock["noticeDisplay"] == "none"
    assert t1_unlock["textareaDisabled"] is False and t1_unlock["compRemoved"] is True
    assert "after unlock edit" in t1_unlock["savedNote"]
    capture_screenshot(ws, "screenshot_v282_journal_modal_today_unlocked.png")

    # =========================================================================
    # TEST 2: Past Day Completed -> Floating Journal Modal HIDES Unmark Btn
    # =========================================================================
    print("\n=== TEST 2: Past day locked in #modal-devotion-journal ===")
    t2 = evaluate(ws, f"""
    (async () => {{
        document.getElementById('btn-close-journal-sheet')?.click();
        await new Promise(r => setTimeout(r, 200));
        await window.renderDevotion({today_info['pastDay']});
        document.getElementById('btn-floating-notepad')?.click();
        await new Promise(r => setTimeout(r, 350));
        const notice = document.getElementById('journal-locked-notice');
        const btn = document.getElementById('btn-journal-modal-unmark');
        const input = document.getElementById('devotion-notes-input');
        return {{
            noticeDisplay: getComputedStyle(notice).display,
            noticeText: document.getElementById('journal-locked-notice-text')?.textContent?.trim(),
            btnHidden: btn.hidden,
            btnDisplay: getComputedStyle(btn).display,
            btnHeight: btn.getBoundingClientRect().height,
            textareaDisabled: input.disabled
        }};
    }})()
    """)
    print("T2:", json.dumps(t2, indent=2))
    assert t2["noticeDisplay"] == "flex"
    assert t2["btnHidden"] is True and t2["btnDisplay"] == "none" and t2["btnHeight"] == 0
    assert t2["textareaDisabled"] is True
    capture_screenshot(ws, "screenshot_v282_journal_modal_past_locked.png")

    # =========================================================================
    # TEST 3: Journal Tab Entry Viewer Modal (#modal-journal-entry)
    # =========================================================================
    print("\n=== TEST 3: Journal Tab Entry Viewer (#modal-journal-entry) ===")
    # Re-complete today so we can open today's completed entry from Journal tab
    evaluate(ws, f"""
    (async () => {{
        document.getElementById('btn-close-journal-sheet')?.click();
        await window.devotionStore.setCompletion('{today_info['todayStr']}', {{
            completed: true,
            completedAt: new Date().toISOString(),
            scheduledDate: '{today_info['todayStr']}',
            isRecovered: false
        }});
        window.switchView('journal');
        await new Promise(r => setTimeout(r, 400));
        const jmSel = document.getElementById('journal-month-select');
        if (jmSel) {{
            jmSel.value = '{today_info['mKey']}';
            jmSel.dispatchEvent(new Event('change', {{ bubbles: true }}));
        }}
        await new Promise(r => setTimeout(r, 450));
    }})()
    """)

    # 3a: Past day entry card -> unmark wrap must be HIDDEN
    t3_past = evaluate(ws, f"""
    (async () => {{
        const cards = Array.from(document.querySelectorAll('#journal-entries-list .journal-entry-card'));
        const pastCard = cards.find(c => c.textContent.includes('Day {today_info['pastDay']}'));
        if (!pastCard) return {{ found: false, cardTexts: cards.map(c => c.textContent.slice(0, 60)) }};
        pastCard.click();
        await new Promise(r => setTimeout(r, 250));
        const wrap = document.getElementById('journal-panel-unmark-wrap');
        const btn = document.getElementById('btn-journal-panel-unmark');
        const result = {{
            found: true,
            panelActive: document.getElementById('modal-journal-entry').classList.contains('active'),
            wrapHidden: wrap.hidden,
            wrapDisplay: getComputedStyle(wrap).display,
            btnHeight: btn.getBoundingClientRect().height
        }};
        document.getElementById('btn-close-journal-panel')?.click();
        await new Promise(r => setTimeout(r, 200));
        return result;
    }})()
    """)
    print("T3 past:", json.dumps(t3_past, indent=2))
    assert t3_past["found"] and t3_past["panelActive"]
    assert t3_past["wrapHidden"] is True and t3_past["wrapDisplay"] == "none" and t3_past["btnHeight"] == 0

    # 3b: Today's completed entry card -> unmark wrap must be VISIBLE and clicking opens unlocked sheet
    t3_today = evaluate(ws, f"""
    (async () => {{
        const cards = Array.from(document.querySelectorAll('#journal-entries-list .journal-entry-card'));
        const todayCard = cards.find(c => c.textContent.includes('Day {today_info['todayDay']}'));
        if (!todayCard) return {{ found: false, cardTexts: cards.map(c => c.textContent.slice(0, 60)) }};
        todayCard.click();
        await new Promise(r => setTimeout(r, 300));
        const wrap = document.getElementById('journal-panel-unmark-wrap');
        const btn = document.getElementById('btn-journal-panel-unmark');
        return {{
            found: true,
            panelActive: document.getElementById('modal-journal-entry').classList.contains('active'),
            wrapHidden: wrap.hidden,
            wrapDisplay: getComputedStyle(wrap).display,
            btnHeight: btn.getBoundingClientRect().height,
            btnText: btn.textContent.trim()
        }};
    }})()
    """)
    print("T3 today:", json.dumps(t3_today, indent=2))
    assert t3_today["found"] and t3_today["panelActive"]
    assert t3_today["wrapHidden"] is False and t3_today["wrapDisplay"] != "none" and t3_today["btnHeight"] > 0
    capture_screenshot(ws, "screenshot_v282_journal_entry_today.png")

    t3_action = evaluate(ws, f"""
    (async () => {{
        document.getElementById('btn-journal-panel-unmark').click();
        await new Promise(r => setTimeout(r, 250));
        document.getElementById('btn-confirm-proceed').click();
        await new Promise(r => setTimeout(r, 900));
        const comp = await window.devotionStore.getCompletion('{today_info['todayStr']}');
        const modal = document.getElementById('modal-devotion-journal');
        const notice = document.getElementById('journal-locked-notice');
        const input = document.getElementById('devotion-notes-input');
        const isDevotionActive = document.getElementById('view-devotion').classList.contains('active');
        return {{
            entryPanelClosed: !document.getElementById('modal-journal-entry').classList.contains('active'),
            isDevotionActive,
            currentDay: window.appState.currentDay,
            journalSheetOpen: modal.classList.contains('active'),
            noticeHidden: getComputedStyle(notice).display === 'none',
            inputEditable: !input.disabled,
            compRemoved: !comp || !comp.completed
        }};
    }})()
    """)
    print("T3 action:", json.dumps(t3_action, indent=2))
    assert t3_action["entryPanelClosed"] and t3_action["isDevotionActive"]
    assert t3_action["currentDay"] == today_info["todayDay"]
    assert t3_action["journalSheetOpen"] and t3_action["noticeHidden"]
    assert t3_action["inputEditable"] and t3_action["compRemoved"]

    # Clean up test records
    evaluate(ws, f"""
    (async () => {{
        await window.devotionStore.removeCompletion('{today_info['pastStr']}');
        await window.devotionStore.deleteNote('{today_info['todayStr']}');
        await window.devotionStore.deleteNote('{today_info['pastStr']}');
    }})()
    """)

    print("\n=== Console Errors & Page Exceptions ===")
    print("Console errors:", console_errors)
    print("Page exceptions:", page_exceptions)
    assert len(console_errors) == 0, f"Found console errors: {console_errors}"
    assert len(page_exceptions) == 0, f"Found page exceptions: {page_exceptions}"

    ws.close()
    print("\nALL v2.8.2 JOURNAL MODAL UNMARK TESTS PASSED!")


if __name__ == "__main__":
    run_tests()
