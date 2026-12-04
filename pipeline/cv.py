"""
pipeline/cv.py

Sync cv_profiles from whatever PDFs live in the gitignored cv/ folder, so the
upcoming fit-score step (embedding similarity to the CV + explicit skill
match) has something precomputed to compare each job posting against,
instead of re-embedding a CV on every query like analyze.py's ad-hoc
analyze_cv() already does for one-off gap analysis.

Each PDF in cv/ is one profile, named after its filename stem:
cv/data-engineering.pdf -> profile_name "data-engineering". Add or replace a
variant just by dropping a PDF in - no code change needed.

Run with:
    python3 -m pipeline.cv
"""
import glob
import os
import re

from google import genai
from pypdf import PdfReader

from pipeline.db import get_connection
from pipeline.embed import content_hash_of, vector_literal
from pipeline.retrieve import embed_query
from pipeline.transform import extract_skills

CV_DIR = "cv"

# Deliberately broad - this only ever runs on CV text, not job descriptions,
# so a false positive just redacts something harmless (e.g. a long reference
# number); the real risk here is under-redacting and sending a phone number
# to Gemini, not over-redacting.
EMAIL_PATTERN = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_PATTERN = re.compile(r"(?:\+?\d[\d\s/().-]{7,}\d)")


def extract_pdf_text(path):
    """Plain text of every page, in order. pypdf (pure Python, no system
    dependency like poppler) - chosen so this runs the same in his real venv
    and in any CI/sandbox environment without extra install steps."""
    reader = PdfReader(path)
    return "\n".join(page.extract_text() or "" for page in reader.pages)


def strip_pii(text):
    """
    Remove email addresses and phone numbers before this text is ever sent to
    Gemini or stored in cv_profiles - matching the design note from the 20
    Nov BA build log ("strip phone/email"). A CV's embedding and skill
    extraction don't need contact details, and there's no reason to hand
    them to a third-party API or keep them in a DB column, even one that's
    already supposed to hold de-identified text.
    """
    text = EMAIL_PATTERN.sub("[email removed]", text)
    text = PHONE_PATTERN.sub("[phone removed]", text)
    return text


def find_cv_files():
    """Every PDF currently sitting in cv/, sorted for a stable, predictable
    processing order."""
    return sorted(glob.glob(os.path.join(CV_DIR, "*.pdf")))


def load_cv_profile(path):
    """Read one CV PDF end to end: extract text, strip PII. Returns
    (profile_name, cleaned_text)."""
    profile_name = os.path.splitext(os.path.basename(path))[0]
    raw_text = extract_pdf_text(path)
    cleaned = strip_pii(raw_text)
    return profile_name, cleaned


def upsert_cv_profile(cur, client, profile_name, cleaned_text):
    """
    Embed and store one CV profile, skipping the Gemini call entirely if the
    text hasn't changed since last time - same content_hash change-detection
    pattern as pipeline/embed.py and jobs.content_hash, just scoped to one
    row per profile_name instead of one row per posting.

    Embeds with RETRIEVAL_QUERY (via retrieve.py's embed_query), not
    RETRIEVAL_DOCUMENT like job postings get in embed.py - a CV is the
    QUERY side of the match (same asymmetry find_matching_jobs() already
    relies on for its own ad-hoc CV-vs-postings search), so the upcoming
    fit score can compare this stored vector directly against jobs.embedding
    without recomputing anything.

    Returns True if the profile was (re)embedded, False if it was already
    up to date.
    """
    current_hash = content_hash_of(cleaned_text)
    cur.execute("SELECT content_hash FROM cv_profiles WHERE profile_name = %s", (profile_name,))
    row = cur.fetchone()
    if row and row[0] == current_hash:
        return False

    values = embed_query(client, cleaned_text)
    skills = extract_skills(cleaned_text)
    cur.execute(
        """
        INSERT INTO cv_profiles (profile_name, content_hash, embedding, skills, updated_at)
        VALUES (%s, %s, %s::vector, %s, clock_timestamp())
        ON CONFLICT (profile_name) DO UPDATE SET
            content_hash = EXCLUDED.content_hash,
            embedding = EXCLUDED.embedding,
            skills = EXCLUDED.skills,
            updated_at = clock_timestamp()
        """,
        (profile_name, current_hash, vector_literal(values), skills),
    )
    return True


def sync_cv_profiles():
    """Load every CV PDF in cv/, embed/store whichever ones are new or
    changed, skip the rest. Mirrors embed_missing_jobs()'s change-detection
    shape, one profile at a time instead of one posting at a time."""
    client = genai.Client()
    conn = get_connection()
    cur = conn.cursor()

    updated = 0
    unchanged = 0
    for path in find_cv_files():
        profile_name, cleaned = load_cv_profile(path)
        if not cleaned.strip():
            print(f"Skipped {profile_name}: no extractable text")
            continue
        if upsert_cv_profile(cur, client, profile_name, cleaned):
            conn.commit()
            updated += 1
            print(f"Embedded/updated profile: {profile_name}")
        else:
            unchanged += 1
            print(f"Unchanged, skipped: {profile_name}")

    conn.close()
    print(f"{updated} profile(s) updated, {unchanged} unchanged.")
    return updated, unchanged


if __name__ == "__main__":
    sync_cv_profiles()
