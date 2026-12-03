"""Set content_hash on rows that already have an embedding, with NO Gemini calls.

Run once, right after deploying the trim_for_embedding/content_hash change in
embed.py. Without this, every already-embedded row has content_hash = NULL,
so embed_missing_jobs()'s "has the content changed?" check would see every
single one as changed and re-embed the whole dataset for no real reason -
burning Gemini embedding quota on vectors that would come out identical.

This computes content_hash from the CURRENT trimmed title+description (the
exact same trim_for_embedding() used for real embedding calls) but never
calls the embedding API - it's a pure local hash backfill. The one accepted
approximation: an existing embedding was computed from the full untrimmed
description (the pre-3-Dec behavior), while the hash recorded here reflects
the trimmed text - for any description under EMBED_MAX_CHARS the two are
byte-identical anyway, and for longer ones the practical difference is only
the trailing boilerplate this trim was designed to drop in the first place.
Going forward, any REAL content change is still caught correctly, since a
changed description produces a different hash regardless of this one-time
approximation.

Usage:  python3 -m pipeline.backfill_content_hash           (dry run, shows what would change)
        python3 -m pipeline.backfill_content_hash --apply   (writes content_hash)
"""
import argparse

from pipeline.db import get_connection
from pipeline.embed import trim_for_embedding, content_hash_of


def backfill(apply=False):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT job_id, title, description FROM jobs "
                "WHERE embedding IS NOT NULL AND content_hash IS NULL"
            )
            rows = cur.fetchall()

        updates = []
        skipped = 0
        for job_id, title, description in rows:
            trimmed = trim_for_embedding(title, description)
            if not trimmed.strip():
                skipped += 1
                continue
            updates.append((job_id, content_hash_of(trimmed)))

        print(f"Checked {len(rows)} already-embedded row(s) with no content_hash yet.")
        print(f"{len(updates)} would get a content_hash set, {skipped} have no usable text.")

        if apply and updates:
            with conn:
                with conn.cursor() as cur:
                    for job_id, chash in updates:
                        cur.execute("UPDATE jobs SET content_hash = %s WHERE job_id = %s", (chash, job_id))
            print(f"Applied: content_hash set on {len(updates)} row(s).")
        elif updates:
            print("Dry run only. Add --apply to write these.")
    finally:
        conn.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--apply", action="store_true", help="write content_hash to matching rows")
    backfill(parser.parse_args().apply)
