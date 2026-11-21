"""Compute dedupe_key for every existing posting with the current normalization rules.

No network calls, no Gemini: dedupe_key is pure string normalization over
already-stored title/company/city. Run once after applying migration 002,
and again any time dedupe_key()'s rules change (same "rescore" idea as
rescore_experience.py).

Usage:  python3 -m pipeline.backfill_dedupe           (dry run, shows duplicate groups found)
        python3 -m pipeline.backfill_dedupe --apply   (writes dedupe_key to every row)
"""
import argparse
from collections import defaultdict

from pipeline.db import get_connection
from pipeline.transform import dedupe_key


def backfill(apply=False):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT job_id, title, company, city, source FROM jobs")
            rows = cur.fetchall()

        keyed = []
        groups = defaultdict(list)
        for job_id, title, company, city, source in rows:
            key = dedupe_key(title, company, city)
            keyed.append((job_id, key))
            groups[key].append((job_id, title, company, source))

        # A blank key ("||", from a row missing title/company/city entirely)
        # is never treated as a duplicate group - grouping on "nothing in
        # common" would be a false positive waiting to happen, not a real find.
        duplicate_groups = {
            key: members for key, members in groups.items()
            if key != "||" and len(members) > 1
        }
        extra_rows = sum(len(members) - 1 for members in duplicate_groups.values())

        print(f"Checked {len(rows)} postings.")
        print(f"{len(duplicate_groups)} duplicate group(s) found, {extra_rows} extra row(s) total.")
        for members in duplicate_groups.values():
            sources = ", ".join(sorted({source or "arbeitnow" for _, _, _, source in members}))
            print(f"  [{sources}] {members[0][1]} @ {members[0][2]} ({len(members)}x)")

        if apply:
            with conn:
                with conn.cursor() as cur:
                    for job_id, key in keyed:
                        cur.execute("UPDATE jobs SET dedupe_key = %s WHERE job_id = %s", (key, job_id))
            print(f"Applied: dedupe_key set on {len(keyed)} row(s).")
        else:
            print("Dry run only. Add --apply to write dedupe_key to every row.")
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="write dedupe_key to every row")
    backfill(parser.parse_args().apply)
