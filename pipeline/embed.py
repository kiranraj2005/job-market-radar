import time
import hashlib

from google import genai
from google.genai import types
from google.genai.errors import ClientError
from pipeline.db import get_connection

EMBEDDING_MODEL = "gemini-embedding-001"
EMBED_MAX_CHARS = 2000   # see trim_for_embedding


def trim_for_embedding(title, description):
    """
    Build the exact text sent to the embedding model: the title (kept in
    full - it carries the strongest signal for matching: role, seniority)
    plus as much of the description as fits in EMBED_MAX_CHARS. Real
    descriptions run long (BA's external postings alone had a median of
    ~2,600-2,950 chars, per the 20 Nov build log) and typically put the
    substantive requirements/responsibilities near the top, with
    boilerplate (company blurb, equal-opportunity statement, benefits
    list) trailing at the end - truncating keeps the embedding focused on
    the part that actually distinguishes one posting from another, and
    keeps each embedding call cheaper.

    content_hash_of() must always be called on THIS function's output,
    never on the raw description - the hash has to reflect exactly what
    was (or would be) embedded, not the full untrimmed text.
    """
    title = title or ""
    description = description or ""
    return f"{title}\n\n{description}"[:EMBED_MAX_CHARS]


def content_hash_of(text):
    """
    SHA-256 of the exact text that was embedded - the same
    content-addressing idea as cv_profiles.content_hash (not yet wired
    up as of 3 Dec 2026, but the same pattern), used here to tell a
    genuinely changed posting apart from one that was merely re-upserted
    with identical content (BA's change-detection can re-touch a row via
    load_jobs() without the actual description text changing at all).
    """
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def embed_text(client, text, max_retries=5, base_delay=65):
    """
    Call embed_content, retrying on the free tier's PER-MINUTE token quota
    (429 RESOURCE_EXHAUSTED on generativelanguage.googleapis.com/embed_content_free_tier_tokens,
    30,000 tokens/minute). This is a different animal from the daily
    gemini-3.8-flash generation quota (hard cap, 20/day, not worth retrying
    until it resets ~16h later - see resolve_experience's plain
    except Exception in load.py): the embedding quota resets every 60
    seconds and the API itself reports a ~60s retryDelay in the error, so
    a short wait and retry succeeds almost every time.

    Hit for real on 3 Dec 2026: embed_missing_jobs() calling embed_content
    back-to-back with zero delay for ~880 postings blew through the
    per-minute budget within the first batch and permanently skipped 78
    postings that a retry would have caught (confirmed: all 78 left
    content_hash unset, so they weren't silently miscounted as embedded).
    Only retries code 429 specifically - any other ClientError (bad
    request, auth) re-raises immediately rather than burning 5 x 65s on
    something a retry can never fix.
    """
    for attempt in range(max_retries):
        try:
            result = client.models.embed_content(
                model=EMBEDDING_MODEL,
                contents=text,
                config=types.EmbedContentConfig(task_type="RETRIEVAL_DOCUMENT"),
            )
            return result.embeddings[0].values
        except ClientError as e:
            if getattr(e, "code", None) != 429 or attempt == max_retries - 1:
                raise
            print(f"Embedding quota hit (attempt {attempt + 1}/{max_retries}), retrying in {base_delay}s...")
            time.sleep(base_delay)


def vector_literal(values):
    """Format a list of floats as a Postgres vector literal, e.g. '[0.1,0.2,...]',
    so it can be cast with ::vector in SQL. No extra pgvector Python package
    needed — Postgres parses this text form natively."""
    return "[" + ",".join(str(v) for v in values) + "]"


def embed_missing_jobs():
    """
    Embed every posting whose content has actually changed since it was
    last embedded - not just ones that have never been embedded at all.
    Compares a freshly computed content_hash (over trim_for_embedding's
    output) against what's stored on the row; a posting whose trimmed
    text is unchanged is skipped even if its raw description was
    re-upserted, so this never spends a Gemini embedding call on content
    that would produce the exact same vector as before.

    Needs content_hash already backfilled on existing rows (see
    pipeline/backfill_content_hash.py) - a row with embedding set but
    content_hash still NULL would otherwise look "changed" here and get
    needlessly re-embedded the first time this runs after the switch
    from the old embedding IS NULL check.
    """
    client = genai.Client()
    conn = get_connection()
    cur = conn.cursor()

    cur.execute("SELECT job_id, title, description, content_hash FROM jobs WHERE description IS NOT NULL")
    rows = cur.fetchall()

    embedded = 0
    skipped = 0
    unchanged = 0
    for job_id, title, description, stored_hash in rows:
        trimmed = trim_for_embedding(title, description)
        if not trimmed.strip():
            print(f"Skipped {job_id}: no description text")
            skipped += 1
            continue

        current_hash = content_hash_of(trimmed)
        if current_hash == stored_hash:
            unchanged += 1
            continue

        try:
            values = embed_text(client, trimmed)
            cur.execute(
                "UPDATE jobs SET embedding = %s::vector, content_hash = %s WHERE job_id = %s",
                (vector_literal(values), current_hash, job_id),
            )
            conn.commit()
            embedded += 1
        except Exception as e:
            conn.rollback()
            print(f"Skipped {job_id}: {e}")
            skipped += 1

    conn.close()
    print(f"{unchanged} already up to date, no re-embed needed.")
    return embedded, skipped


if __name__ == "__main__":
    embedded, skipped = embed_missing_jobs()
    print(f"Embedded {embedded} jobs, skipped {skipped}.")
