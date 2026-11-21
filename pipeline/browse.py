"""
pipeline/browse.py

Plain filtered browsing of the jobs table - no embeddings, no Gemini,
just SQL (plus two pure-function steps, see below). Kept separate from
retrieve.py (which is specifically RAG vector search) because this is a
different concern: letting the web app list/filter postings directly.
"""

from collections import defaultdict

from pipeline.db import get_connection
from pipeline.transform import looks_entry_level


def _collapse_duplicates(jobs):
    """
    Keep one row per dedupe_key, preferring the posting with the longest
    description (the more complete one to actually show), then the most
    recently fetched as the tiebreaker.

    Rows with no dedupe_key yet (not backfilled) or a blank one ("||",
    every field missing) are NEVER collapsed together - each counts as
    its own group, keyed by its own job_id - so a gap in the data can
    only ever show MORE rows than it should, never silently hide
    postings that might not actually be duplicates.
    """
    groups = defaultdict(list)
    for job in jobs:
        key = job["dedupe_key"]
        group_key = key if (key and key != "||") else f"__unique__{job['job_id']}"
        groups[group_key].append(job)

    return [
        max(members, key=lambda j: (len(j["description"] or ""), j["fetched_at"]))
        for members in groups.values()
    ]


def list_jobs(entry_level_only=False, role_type=None, remote_only=False, limit=200):
    """
    Return jobs matching the given filters, most recently fetched first,
    with duplicates (same dedupe_key - see _collapse_duplicates above)
    already collapsed to one row.

    IMPORTANT about entry_level_only: experience_mismatch alone is NOT
    enough to mean "genuinely entry-level". experience_mismatch is only
    ever set True for postings whose TITLE claimed entry-level AND we
    found evidence of a real experience requirement. For a posting that
    never claimed entry-level in the first place (e.g. "Principal AI
    Engineer"), experience_mismatch is also False - not because it's
    entry-level-friendly, but because that question was never asked of
    it. Filtering on experience_mismatch = FALSE alone would therefore
    let every senior/unrelated posting through alongside the genuine
    entry-level ones.

    The correct check is two-part: the title has to actually read as
    entry-level (looks_entry_level, same pure function used at load
    time) AND it must not have been flagged as a mismatch. This is done
    in Python rather than SQL since looks_entry_level is a cheap regex
    check on text we're already fetching, not something worth a second
    DB round trip or a new persisted column for.

    Known limitation: when entry_level_only is False, the DB fetch is
    already capped at `limit` rows (most recent first) BEFORE
    duplicates are collapsed, so a heavily-duplicated recent batch can
    return fewer than `limit` distinct postings even if more exist
    further back. Not fixed here - the ~4% duplicate rate measured in
    the current dataset makes this a minor, rare effect, not worth the
    pagination rework yet.
    """
    conn = get_connection()
    cur = conn.cursor()

    clauses = []
    params = []

    if role_type:
        clauses.append("role_type = %s")
        params.append(role_type)
    if remote_only:
        clauses.append("remote = TRUE")

    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    params.append(limit if not entry_level_only else limit * 4)
    # When filtering to entry-level-only, over-fetch before the Python-side
    # filter narrows it down, so a real limit-sized page still comes back
    # instead of being cut short by rows that get filtered out afterward.

    cur.execute(
        f"""
        SELECT job_id, title, company, city, remote, role_type, posting_url,
               posted_at, min_years_required, experience_mismatch,
               description, fetched_at, dedupe_key
        FROM jobs
        {where}
        ORDER BY fetched_at DESC
        LIMIT %s
        """,
        params,
    )
    rows = cur.fetchall()
    conn.close()

    jobs = [
        {
            "job_id": r[0], "title": r[1], "company": r[2], "city": r[3],
            "remote": r[4], "role_type": r[5], "posting_url": r[6],
            "posted_at": r[7], "min_years_required": r[8], "experience_mismatch": r[9],
            "description": r[10], "fetched_at": r[11], "dedupe_key": r[12],
        }
        for r in rows
    ]

    jobs = _collapse_duplicates(jobs)

    if entry_level_only:
        jobs = [
            j for j in jobs
            if looks_entry_level(j["title"]) and not j["experience_mismatch"]
        ]
        jobs = jobs[:limit]

    return jobs


def duplicate_stats():
    """
    Report how many postings in the full dataset are duplicates of
    another row (same dedupe_key), broken down by the SOURCE of the
    duplicate rows - e.g. "arbeitnow: 6, bundesagentur: 1" says whether
    duplicates are mostly arbeitnow reposts or cross-source collisions
    with BA, which is the operationally useful question (whether it's
    worth tightening one source's own repost detection vs. the
    cross-source city/company normalization).

    Uses the newest-fetched row in each group as "the keeper" purely for
    counting purposes - a simpler, independent tiebreaker from
    _collapse_duplicates' longest-description rule above, since this
    function only needs a count, not which row the app actually shows.
    Rows with no dedupe_key yet, or a blank one, are excluded - same
    reasoning as _collapse_duplicates.
    """
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT job_id, dedupe_key, source, fetched_at FROM jobs")
    rows = cur.fetchall()
    conn.close()

    groups = defaultdict(list)
    for job_id, key, source, fetched_at in rows:
        if key and key != "||":
            groups[key].append((job_id, source or "arbeitnow", fetched_at))

    duplicate_groups = [members for members in groups.values() if len(members) > 1]

    by_source = defaultdict(int)
    extra_rows = 0
    for members in duplicate_groups:
        newest_first = sorted(members, key=lambda m: m[2], reverse=True)
        for _, source, _ in newest_first[1:]:          # every member but the keeper
            by_source[source] += 1
            extra_rows += 1

    return {
        "total_postings": len(rows),
        "duplicate_groups": len(duplicate_groups),
        "extra_rows": extra_rows,
        "by_source": dict(by_source),
    }


def distinct_role_types():
    """Role types actually present in the data, for populating a filter dropdown
    without hardcoding values that could drift from what extract.py classifies."""
    conn = get_connection()
    cur = conn.cursor()
    cur.execute("SELECT DISTINCT role_type FROM jobs WHERE role_type IS NOT NULL ORDER BY role_type")
    values = [r[0] for r in cur.fetchall()]
    conn.close()
    return values


if __name__ == "__main__":
    all_jobs = list_jobs()
    entry_level_jobs = list_jobs(entry_level_only=True)
    print(f"Total jobs (up to limit, duplicates collapsed): {len(all_jobs)}")
    print(f"Genuinely entry-level only: {len(entry_level_jobs)}")
    for j in entry_level_jobs:
        print(f"  - {j['title']} @ {j['company']}")
    print(f"Role types in data: {distinct_role_types()}")
    print(f"Duplicate stats: {duplicate_stats()}")
