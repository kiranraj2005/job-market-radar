"""
tests/test_cv.py

Unit tests for the pure text-prep function in pipeline/cv.py (strip_pii).
No network calls, no Gemini, no filesystem/PDF reading - extract_pdf_text,
upsert_cv_profile/sync_cv_profiles aren't tested here, same boundary
test_extract.py/test_extract_ba.py/test_embed.py draw around their own
external calls.

Uses fabricated sample contact details, not real ones, even though this
repo's own cv/ folder is gitignored - a test file still ends up in git
history.

Run with:
    python3 -m pytest tests/test_cv.py -v
"""
from pipeline.cv import strip_pii


def test_strip_pii_removes_email():
    result = strip_pii("Reach me at jane.doe@example.com for details.")
    assert "jane.doe@example.com" not in result
    assert "[email removed]" in result


def test_strip_pii_removes_international_phone():
    result = strip_pii("Call +49 151 12345678 any time.")
    assert "+49 151 12345678" not in result
    assert "[phone removed]" in result


def test_strip_pii_removes_local_format_phone():
    result = strip_pii("Phone: (030) 123-4567.")
    assert "(030) 123-4567" not in result
    assert "[phone removed]" in result


def test_strip_pii_handles_both_in_one_text():
    text = "Jane Doe\nHamburg - +49 171 9876543 - jane.doe@example.com\nSkills: Python, SQL"
    result = strip_pii(text)
    assert "jane.doe@example.com" not in result
    assert "+49 171 9876543" not in result
    assert "Skills: Python, SQL" in result


def test_strip_pii_leaves_clean_text_untouched():
    text = "M.Sc. Informatik. Experience with Python, SQL, Docker, CI/CD pipelines."
    assert strip_pii(text) == text


def test_strip_pii_does_not_touch_short_numbers():
    # Years, counts etc. shouldn't be caught by the phone pattern - it
    # requires at least 9 digits total (7 in the middle + first/last).
    text = "Built 3 pipelines in 2026, cut runtime by 40%."
    assert strip_pii(text) == text
