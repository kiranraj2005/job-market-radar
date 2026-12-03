"""
tests/test_embed.py

Unit tests for the pure text-prep functions in pipeline/embed.py
(trim_for_embedding, content_hash_of). No network calls, no Gemini -
embed_text/embed_missing_jobs aren't tested here, same boundary
test_extract.py/test_extract_ba.py draw around their own network calls.

Run with:
    python3 -m pytest tests/test_embed.py -v
"""
from pipeline.embed import trim_for_embedding, content_hash_of, EMBED_MAX_CHARS


def test_trim_for_embedding_combines_title_and_description():
    result = trim_for_embedding("Senior Data Engineer", "We build pipelines.")
    assert result == "Senior Data Engineer\n\nWe build pipelines."


def test_trim_for_embedding_truncates_long_description():
    long_description = "x" * 5000
    result = trim_for_embedding("Title", long_description)
    assert len(result) == EMBED_MAX_CHARS


def test_trim_for_embedding_keeps_short_text_untruncated():
    result = trim_for_embedding("Title", "Short description.")
    assert result == "Title\n\nShort description."
    assert len(result) < EMBED_MAX_CHARS


def test_trim_for_embedding_handles_none_title():
    result = trim_for_embedding(None, "Description text.")
    assert result == "\n\nDescription text."


def test_trim_for_embedding_handles_none_description():
    result = trim_for_embedding("Title", None)
    assert result == "Title\n\n"


def test_trim_for_embedding_handles_both_none():
    assert trim_for_embedding(None, None) == "\n\n"


def test_content_hash_of_is_deterministic():
    assert content_hash_of("same text") == content_hash_of("same text")


def test_content_hash_of_differs_for_different_text():
    assert content_hash_of("text one") != content_hash_of("text two")


def test_content_hash_of_is_a_sha256_hex_digest():
    result = content_hash_of("anything")
    assert len(result) == 64
    assert all(c in "0123456789abcdef" for c in result)


def test_content_hash_of_sensitive_to_trimming():
    # Guards the exact contract trim_for_embedding/content_hash_of rely on:
    # hashing untrimmed vs. trimmed text must NOT collide, since that's
    # precisely the distinction embed_missing_jobs uses to decide whether
    # to re-embed.
    untrimmed = trim_for_embedding("Title", "x" * 5000)
    assert len(untrimmed) == EMBED_MAX_CHARS   # sanity: this IS the trimmed form
    raw_full_text = "Title\n\n" + "x" * 5000
    assert content_hash_of(untrimmed) != content_hash_of(raw_full_text)
