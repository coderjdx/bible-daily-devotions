import json
import os

def main():
    with open('data/preloaded_verses.json', 'r', encoding='utf-8') as f:
        preloaded = json.load(f)

    os.makedirs('data/verses', exist_ok=True)

    months = [
        ('2026-11', 'data/schedules/2026-11.json'),
        ('2026-12', 'data/schedules/2026-12.json'),
    ]

    for month_key, sched_path in months:
        with open(sched_path, 'r', encoding='utf-8') as f:
            sched = json.load(f)

        bundle = {}
        missing = []
        passage_count = 0

        for day in sched['days']:
            for p in day['passages']:
                passage_count += 1
                key = f"BSB_{p['bookId']}_{p['chapter']}"
                if key not in preloaded:
                    missing.append((day['day'], key))
                    continue
                bundle[key] = preloaded[key]

        assert not missing, f"Missing keys for {month_key}: {missing}"

        # Validate every verse has non-empty string .text
        for k, entry in bundle.items():
            verses = [x for x in entry.get('chapter', {}).get('content', []) if x.get('type') == 'verse']
            assert verses and all(isinstance(v.get('text'), str) and v['text'].strip() for v in verses), (
                f"Invalid verse text in {month_key} key {k}"
            )

        out_path = os.path.join('data/verses', f'{month_key}.json')
        with open(out_path, 'w', encoding='utf-8') as f:
            json.dump(bundle, f, ensure_ascii=False)

        size_kb = os.path.getsize(out_path) / 1024
        print(f"{month_key}: saved {len(bundle)} unique chapters covering {len(sched['days'])} days / {passage_count} passages -> {out_path} ({size_kb:.1f} KB)")

if __name__ == '__main__':
    main()
