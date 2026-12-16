"""Pure UTM / campaign / referrer / referral-code normalisation."""

from __future__ import annotations

import pytest

from travelos.inquiry.attribution import (
    clean_attribution_value,
    clean_referral_code,
    clean_referrer,
    parse_attribution,
)


def test_clean_attribution_value_trims_and_drops_blanks() -> None:
    assert clean_attribution_value("  summer  ", field="utm_source") == "summer"
    assert clean_attribution_value("   ", field="utm_source") is None
    assert clean_attribution_value(None, field="utm_source") is None


def test_clean_attribution_value_rejects_control_characters_and_overlong_values() -> None:
    with pytest.raises(ValueError, match="control"):
        clean_attribution_value("summer\nmerchant", field="utm_source")
    with pytest.raises(ValueError, match="too long"):
        clean_attribution_value("x" * 201, field="utm_source")


def test_referrer_keeps_only_the_origin() -> None:
    assert (
        clean_referrer("https://partner.example.test/offers?email=alice@example.test#section")
        == "https://partner.example.test"
    )
    assert clean_referrer("http://partner.example.test:8080/path") == (
        "http://partner.example.test:8080"
    )


def test_referrer_rejects_non_web_and_credentialed_urls() -> None:
    for value in ("javascript:alert(1)", "mailto:someone@example.test", "/relative/path"):
        with pytest.raises(ValueError, match="http"):
            clean_referrer(value)
    with pytest.raises(ValueError, match="credentials"):
        clean_referrer("https://user:pass@partner.example.test/")


def test_referral_code_is_bounded_and_character_restricted() -> None:
    assert clean_referral_code("  FRIEND-20  ") == "FRIEND-20"
    assert clean_referral_code("") is None
    with pytest.raises(ValueError, match="characters"):
        clean_referral_code("friend 20")
    with pytest.raises(ValueError, match="too long"):
        clean_referral_code("x" * 65)


def test_parse_attribution_normalises_all_supplied_fields() -> None:
    result = parse_attribution(
        {
            "utm_source": " google ",
            "utm_medium": "cpc",
            "utm_campaign": " summer ",
            "utm_term": "family holiday",
            "utm_content": "banner-a",
            "referrer": "https://partner.example.test/path?q=secret",
            "referral_code": "FRIEND-20",
        }
    )
    assert result.as_dict() == {
        "utm_source": "google",
        "utm_medium": "cpc",
        "utm_campaign": "summer",
        "utm_term": "family holiday",
        "utm_content": "banner-a",
        "referrer": "https://partner.example.test",
        "referral_code": "FRIEND-20",
    }


def test_parse_attribution_is_empty_when_everything_is_missing() -> None:
    assert parse_attribution({}).as_dict() == {
        "utm_source": None,
        "utm_medium": None,
        "utm_campaign": None,
        "utm_term": None,
        "utm_content": None,
        "referrer": None,
        "referral_code": None,
    }
