"""
run_pipeline.py

The real entry point: pull live postings from BOTH sources (arbeitnow +
Bundesagentur), run them through the full extract -> transform -> load
pipeline, and report what happened. This is what the daily scheduled
workflow runs, and also what a one-off manual backfill uses - the BA
side just takes bigger --ba-days/--ba-max-details values for a backfill
than the small daily defaults.

Usage:  python3 run_pipeline.py                                  (daily defaults)
        python3 run_pipeline.py --ba-days 28 --ba-max-details 300  (one-off backfill;
            re-run as many times as needed to drain anything BA reports as
            "deferred_to_next_run" - each run picks up where the last left off,
            since skip-unchanged means an already-loaded posting is never re-fetched)
"""
import argparse

from pipeline.extract import extract
from pipeline.extract_ba import extract as extract_ba, load_known_changes
from pipeline.load import load_jobs
from pipeline.trends import capture_snapshot

if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--ba-days", type=int, default=7,
                         help="BA: only postings published in the last N days (default 7, matches the daily feed)")
    parser.add_argument("--ba-max-details", type=int, default=300,
                         help="BA: cap on detail requests this run (default 300)")
    parser.add_argument("--llm-budget", type=int, default=5,
                         help="cap on Gemini Layer 2 calls this run (default 5; pass 0 to skip "
                              "Layer 2 entirely - useful once the free-tier daily quota is already spent, "
                              "so a repeat run doesn't waste minutes retrying calls guaranteed to fail)")
    args = parser.parse_args()

    jobs, stats = extract()
    print(
        f"arbeitnow: extracted {stats['survivors']} survivor postings out of {stats['raw']} raw postings "
        f"({stats['dropped_non_german']} dropped as non-German, "
        f"{stats['dropped_unclassified']} dropped as role-unclassified)."
    )

    known = load_known_changes()
    ba_jobs, ba_stats, _ = extract_ba(days=args.ba_days, max_details=args.ba_max_details, known=known)
    # ba_stats started life as a collections.Counter() inside extract_ba() and comes back as a
    # plain dict (dict(stats)) - a Counter key that was never incremented (e.g. zero detail
    # fetch failures) is simply ABSENT from that dict, not present with value 0. Every lookup
    # here uses .get(key, 0), same defensive pattern extract_ba.py's own __main__ already uses,
    # instead of [key] which would KeyError on exactly that "nothing went wrong" case.
    print(
        f"Bundesagentur: kept {ba_stats.get('kept', 0)} of {ba_stats.get('unique', 0)} unique postings "
        f"({ba_stats.get('skipped_unchanged', 0)} unchanged skipped, "
        f"{ba_stats.get('deferred_to_next_run', 0)} deferred to next run - re-run to pick these up, "
        f"{ba_stats.get('detail_failed', 0)} detail fetch failures)."
    )

    jobs.extend(ba_jobs)
    loaded, skipped = load_jobs(jobs, llm_budget=args.llm_budget)
    print(f"Loaded {loaded} jobs, skipped {skipped}.")

    snapshot = capture_snapshot()
    print(
        f"Captured trend snapshot: {snapshot['total_postings']} total postings, "
        f"{snapshot['entry_level_mismatch_rate']}% entry-level mismatch rate, "
        f"avg {snapshot['avg_min_years_required']} min years required."
    )
