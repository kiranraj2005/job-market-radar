"""
tests/test_fit.py

Unit tests for the pure set logic in pipeline/fit.py (compute_skill_match).
No network calls, no DB - profile_exists/compute_fit_scores aren't tested
here, same boundary the other test files draw around their own DB/API calls.

Run with:
    python3 -m pytest tests/test_fit.py -v
"""
from pipeline.fit import compute_skill_match


def test_compute_skill_match_basic_overlap():
    matched, missing = compute_skill_match(
        job_skills=["Python", "SQL", "Airflow"],
        cv_skills=["Python", "SQL", "Docker"],
    )
    assert matched == ["Python", "SQL"]
    assert missing == ["Airflow"]


def test_compute_skill_match_fully_covered():
    matched, missing = compute_skill_match(
        job_skills=["Python", "SQL"],
        cv_skills=["Python", "SQL", "Docker", "Git"],
    )
    assert matched == ["Python", "SQL"]
    assert missing == []


def test_compute_skill_match_nothing_covered():
    matched, missing = compute_skill_match(
        job_skills=["Scala", "Kafka"],
        cv_skills=["Python", "SQL"],
    )
    assert matched == []
    assert missing == ["Kafka", "Scala"]


def test_compute_skill_match_handles_empty_job_skills():
    # A posting extract_skills() found nothing in (e.g. a short BA summary
    # posting) - nothing to match or miss.
    matched, missing = compute_skill_match(job_skills=[], cv_skills=["Python", "SQL"])
    assert matched == []
    assert missing == []


def test_compute_skill_match_handles_empty_cv_skills():
    matched, missing = compute_skill_match(job_skills=["Python", "SQL"], cv_skills=[])
    assert matched == []
    assert missing == ["Python", "SQL"]


def test_compute_skill_match_handles_none_for_both():
    # array_agg over a job with zero job_skills rows still returns an empty
    # list via COALESCE in the SQL, but this guards the function itself
    # against a bare None too.
    matched, missing = compute_skill_match(job_skills=None, cv_skills=None)
    assert matched == []
    assert missing == []


def test_compute_skill_match_is_sorted():
    matched, missing = compute_skill_match(
        job_skills=["SQL", "Airflow", "Python"],
        cv_skills=["Zebra-tool", "Python", "SQL"],
    )
    assert matched == ["Python", "SQL"]  # alphabetical, not insertion order
    assert missing == ["Airflow"]


def test_compute_skill_match_duplicates_do_not_duplicate_output():
    # Real job_skills rows are already deduped by the job_skills PK
    # (job_id, skill_id), but this shouldn't rely on that to stay correct.
    matched, missing = compute_skill_match(
        job_skills=["Python", "Python", "SQL"],
        cv_skills=["Python", "Python"],
    )
    assert matched == ["Python"]
    assert missing == ["SQL"]
