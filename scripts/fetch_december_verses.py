import json
import urllib.request
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

def main():
    with open('data/schedules/2026-12.json', 'r', encoding='utf-8') as f:
        sched = json.load(f)
    
    with open('data/verses/2026-12.json', 'r', encoding='utf-8') as f:
        preloaded = json.load(f)
        
    needed_chapters = set()
    for day in sched['days']:
        for p in day['passages']:
            needed_chapters.add((p['bookId'], p['chapter']))
            
    print(f"Total distinct chapters needed for December: {len(needed_chapters)}")
    missing = []
    for book_id, ch in sorted(needed_chapters):
        key = f"BSB_{book_id}_{ch}"
        entry = preloaded.get(key)
        content = entry.get('chapter', {}).get('content', []) if isinstance(entry, dict) else []
        verses = [v for v in content if v.get('type') == 'verse']
        has_simple_text = bool(verses) and all(
            isinstance(v.get('text'), str) and bool(v.get('text').strip())
            for v in verses
        )
        if not has_simple_text:
            missing.append((book_id, ch))
            
    print(f"Chapters to fetch (.simple.json): {len(missing)}")
    if not missing:
        print("All chapters are already preloaded in .simple.json format!")
        return

    fetched = {}
    errors = []

    def fetch_one(item):
        book_id, ch = item
        url = f"https://bible.helloao.org/api/BSB/{book_id}/{ch}.simple.json"
        req = urllib.request.Request(url, headers={'User-Agent': 'DailyBibleDevotionPWA/1.0'})
        retries = 3
        for attempt in range(retries):
            try:
                with urllib.request.urlopen(req, timeout=15) as resp:
                    if resp.status == 200:
                        data = json.loads(resp.read().decode('utf-8'))
                        return (f"BSB_{book_id}_{ch}", data)
            except Exception as e:
                if attempt == retries - 1:
                    return (f"BSB_{book_id}_{ch}", str(e))
                time.sleep(1 + attempt)
        return (f"BSB_{book_id}_{ch}", "Failed after retries")

    with ThreadPoolExecutor(max_workers=6) as executor:
        future_to_item = {executor.submit(fetch_one, item): item for item in missing}
        count = 0
        for future in as_completed(future_to_item):
            key, res = future.result()
            count += 1
            if isinstance(res, dict):
                fetched[key] = res
                print(f"[{count}/{len(missing)}] Fetched {key} (verses: {res.get('numberOfVerses')})")
            else:
                errors.append((key, res))
                print(f"[{count}/{len(missing)}] ERROR {key}: {res}")

    if errors:
        print(f"Encountered {len(errors)} errors: {errors}")
        raise RuntimeError("Failed to fetch all required chapters.")

    print("Updating data/verses/2026-12.json...")
    preloaded.update(fetched)
    with open('data/verses/2026-12.json', 'w', encoding='utf-8') as f:
        json.dump(preloaded, f, ensure_ascii=False)
        
    print(f"Successfully saved {len(preloaded)} total chapters to data/verses/2026-12.json!")

if __name__ == '__main__':
    main()
