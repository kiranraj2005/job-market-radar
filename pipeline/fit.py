"""
pipeline/fit.py

Fit score: how well each job posting matches a given CV profile, combining
the two signals the 20 Nov design settled on:
  - embedding similarity (1 - cosine distance between the job's and the CV's
    embedding, via pgvector's <=> operator - same operator retrieve.py's
    find_matching_jobs() already uses for its own ad-hoc CV-vs-postings
    search)
  - explicit skill match: which of a job's extracted skills the CV profile
    already covers (matched) vs. doesn't (missing) - informational, not
    folded into the numeric score itself, so the app can show it as a
    "you're missing: Kubernetes, Airflow" badge rather than hiding it inside
    one blended number.

Deliberately NOT persisted anywhere yet: at 882 postings, a cosine-distance
ORDER BY is a sub-millisecond query, so there's no performance case for a
stored fit_score column (per profile, no less - that would need its own
table). Add one if/when this is actually slow, not before.

Run with:
    python3 -m pipeline.fit --profile data-engineering --top 15
"""
import argparse

from pipeline.db import get_connection

FIT_QUERY = """
    SELECT j.job_id, j.title, j.company, j.posting_url,
           1 - (j.embedding <=> cv.embedding) AS fit_score,
           COALESCE(array_agg(s.skill_name) FILTER (WHERE s.skill_name IS NOT NULL), '{}') AS job_skills,
           cv.skills AS cv_skills
    FROM jobs j
    CROSS JOIN (SELECT embedding, skills FROM cv_profiles WHERE profile_name = %s) cv
    LEFT JOIN job_skills js ON js.job_id = j.job_id
    LEFT JOIN skills s ON s.skill_id = js.skill_id
    WHERE j.embedding IS NOT NULL
    GROUP BY j.job_id, j.title, j.company, j.posting_url, j.embedding, cv.embedding, cv.skills
    ORDER BY fit_score DESC
"""


def compute_skill_match(job_skills, cv_skills):
    """
    Pure set logic, no DB: which of a job's required skills does the CV
    already cover (matched), and which does it not (missing - the real gap
    for that specific posting). Sorted for stable, predictable output.
    """
    job_set = set(job_skills or [])
    cv_set = set(cv_skills or [])
    matched = sorted(job_set & cv_set)
    missing = sorted(job_set - cv_set)
    return matched, missing


def profile_exists(cur, profile_name):
    cur.execute("SELECT 1 FROM cv_profiles WHERE profile_name = %s", (profile_name,))
    return cur.fetchone() is not None


def compute_fit_scores(profile_name, limit=None):
    """
    Rank every embedded job posting against one CV profile. Returns a list of
    dicts (job_id, title, company, posting_url, fit_score, matched_skills,
    missing_skills), best fit first.

    Raises ValueError with an actionable message if profile_name hasn't been
    synced yet (run `python3 -m pipeline.cv` first) - better than silently
    returning zero rows, which a CROSS JOIN against a missing profile would
    otherwise do.
    """
    conn = get_connection()
    cur = conn.cursor()

    if not profile_exists(cur, profile_name):
        conn.close()
        raise ValueError(
            f"No cv_profiles row for {profile_name!r} - run `python3 -m pipeline.cv` "
            f"first (it needs a matching cv/{profile_name}.pdf)."
        )

    query = FIT_QUERY + (" LIMIT %s" if limit else "")
    params = (profile_name, limit) if limit else (profile_name,)
    cur.execute(query, params)
    rows = cur.fetchall()
    conn.close()

    results = []
    for job_id, title, company, posting_url, fit_score, job_skills, cv_skills in rows:
        matched, missing = compute_skill_match(job_skills, cv_skills)
        results.append({
            "job_id": job_id, "title": title, "company": company, "posting_url": posting_url,
            "fit_score": float(fit_score), "matched_skills": matched, "missing_skills": missing,
        })
    return results


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--profile", required=True, help="cv_profiles.profile_name to rank against")
    parser.add_argument("--top", type=int, default=15, help="how many top-fit postings to print")
    args = parser.parse_args()

    for r in compute_fit_scores(args.profile, limit=args.top):
        print(f"{r['fit_score']:.4f}  {r['title']} @ {r['company']}")
        print(f"        matched: {', '.join(r['matched_skills']) or '(none)'}")
        print(f"        missing: {', '.join(r['missing_skills']) or '(none)'}")
        print(f"        {r['posting_url']}")
