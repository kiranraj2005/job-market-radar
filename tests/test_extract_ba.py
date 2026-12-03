"""
tests/test_extract_ba.py

Unit tests for the pure title-classification and Germany-location logic
in pipeline/extract_ba.py - the parts of the BA extractor that run on
already-fetched JSON, not the network calls themselves (get_json,
search_term aren't tested here, same "no network calls" boundary as
test_extract.py draws for extract.py's fetch_all_pages()).

Several cases below are real titles/situations seen in actual BA search
results during the 20 Nov - 3 Dec build, not invented examples - see the
comments on each.

Run with:
    python3 -m pytest tests/test_extract_ba.py -v
"""
from datetime import date, datetime

from pipeline.extract_ba import (
    countries_of,
    german_city,
    normalize_title,
    ba_role_type,
    parse_date,
    parse_timestamp,
    STUDENT_PATTERN,
)


def _location(land, ort):
    return {"adresse": {"land": land, "ort": ort}}


# ---------------------------------------------------------------- countries_of

def test_countries_of_single_german_location():
    record = {"stellenlokationen": [_location("Deutschland", "Berlin")]}
    assert countries_of(record) == {"deutschland"}


def test_countries_of_multiple_countries():
    record = {"stellenlokationen": [_location("Deutschland", "Berlin"), _location("Oesterreich", "Wien")]}
    assert countries_of(record) == {"deutschland", "oesterreich"}


def test_countries_of_missing_stellenlokationen():
    assert countries_of({}) == set()


def test_countries_of_empty_list():
    assert countries_of({"stellenlokationen": []}) == set()


def test_countries_of_location_missing_adresse():
    assert countries_of({"stellenlokationen": [{}]}) == set()


def test_countries_of_land_missing():
    record = {"stellenlokationen": [{"adresse": {"ort": "Berlin"}}]}
    assert countries_of(record) == set()


# ---------------------------------------------------------------- german_city

def test_german_city_single_german_location():
    record = {"stellenlokationen": [_location("Deutschland", "Osnabrück")]}
    assert german_city(record) == "Osnabrück"


def test_german_city_prefers_german_location_when_not_first():
    # External/partner postings sometimes list a non-German location first -
    # the German one should still win, not whichever comes first in the list.
    record = {"stellenlokationen": [_location("Oesterreich", "Wien"), _location("Deutschland", "München")]}
    assert german_city(record) == "München"


def test_german_city_falls_back_to_first_when_none_german():
    record = {"stellenlokationen": [_location("Oesterreich", "Wien"), _location("Luxemburg", "Luxemburg-Stadt")]}
    assert german_city(record) == "Wien"


def test_german_city_no_locations():
    assert german_city({}) is None
    assert german_city({"stellenlokationen": []}) is None


# ---------------------------------------------------------------- normalize_title

def test_normalize_title_strips_gender_tag():
    assert normalize_title("Senior Data Engineer (m/w/d)") == "senior data engineer"


def test_normalize_title_strips_any_parens_not_just_gender_tags():
    # (Senior) and (gn) are real prefixes seen in actual BA titles, not gender
    # tags - normalize_title strips any parenthesized content, generically.
    assert normalize_title("(Senior) SAP Data Engineer (gn) – Inhouse bis ca. 85k") == \
        "sap data engineer – inhouse bis ca. 85k"


def test_normalize_title_hyphen_and_colon_and_asterisk_to_space():
    assert normalize_title("Datenanalyst:in") == "datenanalyst in"
    assert normalize_title("Analyst*in") == "analyst in"
    assert normalize_title("Data-Engineer") == "data engineer"


def test_normalize_title_collapses_whitespace():
    assert normalize_title("KI-Entwicklung   &   Cloud") == "ki entwicklung & cloud"


# ---------------------------------------------------------------- ba_role_type

def test_ba_role_type_english_keyword_via_extract_py():
    assert ba_role_type("(Senior) SAP Data Engineer (gn) – Inhouse bis ca. 85k") == "engineer"


def test_ba_role_type_business_intelligence_real_title():
    # Real title from the 3 Dec backfill run.
    assert ba_role_type("Junior IT-Berater (m/w/d) – Daten & Business Intelligence") == "analyst"


def test_ba_role_type_german_stem_datenanaly():
    assert ba_role_type("Datenanalyst (m/w/d)") == "analyst"


def test_ba_role_type_ki_whole_word():
    # Real title from the 3 Dec backfill run.
    assert ba_role_type("KI Manager (m/w/d)") == "ai"


def test_ba_role_type_ki_does_not_match_inside_another_word():
    # \bki\b must not fire on a word that merely contains "ki", e.g. "Kita".
    assert ba_role_type("Kita-Leitung (m/w/d)") is None


def test_ba_role_type_data_warehouse_stem():
    assert ba_role_type("Data Warehouse Spezialist (m/w/d)") == "engineer"


def test_ba_role_type_databricks_stem():
    assert ba_role_type("Databricks Entwickler (m/w/d)") == "engineer"


def test_ba_role_type_unclassifiable_real_title():
    # Noted in the 20 Nov build log as "not classifiable by title" - locks that
    # finding in rather than silently losing it.
    assert ba_role_type("Wissenschaftliche/r Mitarbeiter/in") is None


def test_ba_role_type_no_match_unrelated_title():
    assert ba_role_type("Empfangsmitarbeiter (m/w/d)") is None


# ---------------------------------------------------------------- parse_date

def test_parse_date_plain_iso_date():
    assert parse_date("2026-11-20") == date(2026, 11, 20)


def test_parse_date_iso_timestamp_takes_date_part_only():
    assert parse_date("2026-11-20T00:00:00") == date(2026, 11, 20)


def test_parse_date_none():
    assert parse_date(None) is None


def test_parse_date_invalid_string():
    assert parse_date("not-a-date") is None


def test_parse_date_empty_string():
    assert parse_date("") is None


# ---------------------------------------------------------------- parse_timestamp

def test_parse_timestamp_with_z_suffix():
    assert parse_timestamp("2026-11-20T14:30:00Z") == datetime(2026, 11, 20, 14, 30, 0)


def test_parse_timestamp_with_explicit_offset_drops_tzinfo():
    # tzinfo is stripped (not converted to UTC first) so it compares cleanly
    # with the naive TIMESTAMP column - the wall-clock numbers in the string
    # are kept as-is.
    result = parse_timestamp("2026-11-20T14:30:00+01:00")
    assert result == datetime(2026, 11, 20, 14, 30, 0)
    assert result.tzinfo is None


def test_parse_timestamp_none_and_blank():
    assert parse_timestamp(None) is None
    assert parse_timestamp("") is None


def test_parse_timestamp_invalid_string():
    assert parse_timestamp("not-a-timestamp") is None


# ---------------------------------------------------------------- STUDENT_PATTERN

def test_student_pattern_werkstudent():
    assert STUDENT_PATTERN.search("Werkstudent (m/w/d) Data Science")


def test_student_pattern_praktikum():
    assert STUDENT_PATTERN.search("Praktikum Data Analytics")


def test_student_pattern_masterarbeit():
    assert STUDENT_PATTERN.search("Masterarbeit: ML Pipelines")


def test_student_pattern_intern_whole_word():
    assert STUDENT_PATTERN.search("Intern Data Analyst")


def test_student_pattern_does_not_match_international():
    # \bintern\b must not fire on "International" - a real false-positive risk
    # this word-boundary guards against.
    assert STUDENT_PATTERN.search("International Data Analyst") is None


def test_student_pattern_senior_role_no_match():
    assert STUDENT_PATTERN.search("Senior Data Engineer") is None
