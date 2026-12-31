import json
import os
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

SCHEDULE_OUT = "data/schedules/2027-01.json"
VERSES_OUT = "data/verses/2027-01.json"

PLAN = [
    (1, "LUK", "Luke", 1, 3),
    (2, "LUK", "Luke", 4, 6),
    (3, "LUK", "Luke", 7, 9),
    (4, "LUK", "Luke", 10, 13),
    (5, "LUK", "Luke", 14, 16),
    (6, "LUK", "Luke", 17, 19),
    (7, "LUK", "Luke", 20, 22),
    (8, "LUK", "Luke", 23, 24),
    (9, "ACT", "Acts", 1, 3),
    (10, "ACT", "Acts", 4, 7),
    (11, "ACT", "Acts", 8, 10),
    (12, "ACT", "Acts", 11, 14),
    (13, "ACT", "Acts", 15, 18),
    (14, "ACT", "Acts", 19, 23),
    (15, "ACT", "Acts", 24, 28),
    (16, "GAL", "Galatians", 1, 3),
    (17, "GAL", "Galatians", 4, 6),
    (18, "1TH", "1 Thessalonians", 1, 3),
    (19, "1TH", "1 Thessalonians", 4, 5),
    (20, "2TH", "2 Thessalonians", 1, 3),
    (21, "1CO", "1 Corinthians", 1, 4),
    (22, "1CO", "1 Corinthians", 5, 7),
    (23, "1CO", "1 Corinthians", 8, 10),
    (24, "1CO", "1 Corinthians", 11, 14),
    (25, "1CO", "1 Corinthians", 15, 16),
    (26, "2CO", "2 Corinthians", 1, 3),
    (27, "2CO", "2 Corinthians", 4, 7),
    (28, "2CO", "2 Corinthians", 8, 9),
    (29, "2CO", "2 Corinthians", 10, 13),
    (30, "ROM", "Romans", 1, 2),
    (31, "ROM", "Romans", 3, 4),
]


def format_duration_ms(total_seconds):
    mins = total_seconds // 60
    secs = total_seconds % 60
    return f"{mins}m {secs}s"


def format_duration_hms(total_seconds):
    hrs = total_seconds // 3600
    rem = total_seconds % 3600
    mins = rem // 60
    secs = rem % 60
    if hrs > 0:
        return f"{hrs}h {mins}m {secs}s"
    return f"{mins}m {secs}s"


def count_chapter_words(data):
    content = data.get("chapter", {}).get("content", []) if isinstance(data, dict) else []
    words = 0
    for item in content:
        if item.get("type") == "verse" and isinstance(item.get("text"), str):
            words += len(item["text"].split())
    return words


def validate_chapter(data):
    if not isinstance(data, dict):
        return False
    content = data.get("chapter", {}).get("content", [])
    verses = [v for v in content if v.get("type") == "verse"]
    return bool(verses) and all(isinstance(v.get("text"), str) and bool(v["text"].strip()) for v in verses)


def fetch_one(book_id, ch):
    url = f"https://bible.helloao.org/api/BSB/{book_id}/{ch}.simple.json"
    req = urllib.request.Request(url, headers={"User-Agent": "DailyBibleDevotionPWA/1.0"})
    for attempt in range(4):
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                if resp.status == 200:
                    data = json.loads(resp.read().decode("utf-8"))
                    if validate_chapter(data):
                        return (f"BSB_{book_id}_{ch}", data)
                    raise ValueError("Invalid or empty chapter verse text")
        except Exception as e:
            if attempt == 3:
                return (f"BSB_{book_id}_{ch}", str(e))
            time.sleep(1 + attempt)
    return (f"BSB_{book_id}_{ch}", "Failed after retries")


def main():
    os.makedirs("data/schedules", exist_ok=True)
    os.makedirs("data/verses", exist_ok=True)

    existing_verses = {}
    if os.path.exists(VERSES_OUT):
        with open(VERSES_OUT, "r", encoding="utf-8") as f:
            existing_verses = json.load(f)

    needed = []
    for _, book_id, _, ch_start, ch_end in PLAN:
        for ch in range(ch_start, ch_end + 1):
            needed.append((book_id, ch))

    assert len(needed) == len(set(needed)), "Duplicate chapters detected in plan!"
    print(f"Total unique chapters needed for January 2027: {len(needed)}")

    missing = []
    for book_id, ch in needed:
        key = f"BSB_{book_id}_{ch}"
        if not validate_chapter(existing_verses.get(key)):
            missing.append((book_id, ch))

    print(f"Chapters to fetch from HelloAO API: {len(missing)}")
    errors = []
    if missing:
        with ThreadPoolExecutor(max_workers=8) as executor:
            futures = {executor.submit(fetch_one, b, c): (b, c) for b, c in missing}
            done_count = 0
            for fut in as_completed(futures):
                key, result = fut.result()
                done_count += 1
                if isinstance(result, dict):
                    existing_verses[key] = result
                    print(f"[{done_count}/{len(missing)}] Fetched {key} ({result.get('numberOfVerses')} verses)")
                else:
                    errors.append((key, result))
                    print(f"[{done_count}/{len(missing)}] ERROR {key}: {result}")

    if errors:
        raise RuntimeError(f"Failed to fetch {len(errors)} chapters: {errors}")

    # Validate all 99 chapters
    ordered_bundle = {}
    for book_id, ch in needed:
        key = f"BSB_{book_id}_{ch}"
        if not validate_chapter(existing_verses.get(key)):
            raise RuntimeError(f"Validation failed for {key}")
        ordered_bundle[key] = existing_verses[key]

    with open(VERSES_OUT, "w", encoding="utf-8") as f:
        json.dump(ordered_bundle, f, ensure_ascii=False)
    size_kb = os.path.getsize(VERSES_OUT) / 1024
    print(f"Saved {len(ordered_bundle)} validated chapters to {VERSES_OUT} ({size_kb:.1f} KB)")

    # Build schedule JSON with reading time estimates (~180 wpm)
    days = []
    total_seconds_all = 0
    for day_num, book_id, book_name, ch_start, ch_end in PLAN:
        passages = []
        day_words = 0
        for ch in range(ch_start, ch_end + 1):
            passages.append({
                "bookId": book_id,
                "bookName": book_name,
                "chapter": ch,
                "fromVerse": None,
                "toVerse": None,
                "label": f"{book_name} {ch}",
                "section": "New Testament"
            })
            day_words += count_chapter_words(ordered_bundle[f"BSB_{book_id}_{ch}"])

        day_secs = max(60, round(day_words / 180 * 60))
        total_seconds_all += day_secs
        days.append({
            "day": day_num,
            "scriptures": f"{book_name} {ch_start}\u2013{ch_end}",
            "count": len(passages),
            "time": format_duration_ms(day_secs),
            "dayOfYear": day_num,
            "passages": passages,
            "date": f"2027-01-{day_num:02d}"
        })

    avg_secs = round(total_seconds_all / len(days))
    schedule = {
        "title": "Daily Devotions Guide - January 2027",
        "readingPlan": "The Bible Dept. with Dr. Manny Arango",
        "monthKey": "2027-01",
        "monthName": "January 2027",
        "year": 2027,
        "month": 1,
        "daysCount": 31,
        "totalMonthlyWordEngagement": format_duration_hms(total_seconds_all),
        "monthlyAverageWordEngagement": format_duration_ms(avg_secs),
        "days": days
    }

    with open(SCHEDULE_OUT, "w", encoding="utf-8") as f:
        json.dump(schedule, f, indent=2, ensure_ascii=False)
    print(f"Saved {len(days)} days to {SCHEDULE_OUT} (total: {schedule['totalMonthlyWordEngagement']}, avg: {schedule['monthlyAverageWordEngagement']})")


if __name__ == "__main__":
    main()
