from datetime import date

import pytest

from app import domain
from app.passwords import hash_password, verify_password
from insurance_common.errors import BusinessRuleViolation

pytestmark = pytest.mark.unit

TODAY = date(2026, 12, 1)


def test_cs_tc_04_exactly_18_today_is_accepted():
    domain.check_age(date(2008, 12, 1), TODAY)


def test_cs_tc_05_one_day_short_of_18_is_rejected():
    with pytest.raises(BusinessRuleViolation) as exc:
        domain.check_age(date(2008, 12, 2), TODAY)
    assert exc.value.code == "AGE_REQUIREMENT_NOT_MET"


@pytest.mark.parametrize("dob", [date(2026, 12, 2), date(1926, 11, 30)])
def test_cs_tc_06_future_or_implausible_dob_rejected(dob):
    with pytest.raises(BusinessRuleViolation) as exc:
        domain.check_age(dob, TODAY)
    assert exc.value.code == "AGE_REQUIREMENT_NOT_MET"


def test_exactly_100_years_ago_is_accepted():
    domain.check_age(date(1926, 12, 1), TODAY)


def test_age_on_leap_day_birthday():
    assert domain.age_on(date(2008, 2, 29), date(2026, 2, 28)) == 17
    assert domain.age_on(date(2008, 2, 29), date(2026, 3, 1)) == 18


@pytest.mark.parametrize(
    "password",
    ["secret123", "SECRET123", "SecretOnly", "Sec12ab", "A1" + "a" * 127],
    ids=["no-upper", "no-lower", "no-digit", "7-chars", "129-chars"],
)
def test_cs_tc_07_weak_passwords_rejected(password):
    with pytest.raises(BusinessRuleViolation) as exc:
        domain.check_password_strength(password)
    assert exc.value.code == "WEAK_PASSWORD"


@pytest.mark.parametrize("password", ["Secret12", "A1" + "a" * 126])
def test_cs_tc_07_password_length_boundaries_accepted(password):
    domain.check_password_strength(password)


def test_cs_tc_08_password_hashed_with_pbkdf2_600k():
    encoded = hash_password("Secret123", 600_000)
    algorithm, iterations, _salt, _digest = encoded.split("$")
    assert algorithm == "pbkdf2_sha256"
    assert iterations == "600000"
    assert "Secret123" not in encoded
    assert verify_password("Secret123", encoded)
    assert not verify_password("Secret124", encoded)


def test_cs_tc_08_same_password_gets_different_salt():
    assert hash_password("Secret123", 1000) != hash_password("Secret123", 1000)


@pytest.mark.parametrize("encoded", ["garbage", "md5$1$a$b", "pbkdf2_sha256$x$a$b"])
def test_verify_rejects_malformed_hash(encoded):
    assert not verify_password("Secret123", encoded)


@pytest.mark.parametrize("raw", ["9876543210", "+91 98765-43210", "09876543210", "+919876543210"])
def test_cs_tc_09_phone_variants_normalised(raw):
    assert domain.normalise_phone(raw) == "+919876543210"


@pytest.mark.parametrize("raw", ["5876543210", "987654321", "+1 9876543210", "98765432100"])
def test_cs_tc_09_invalid_phones_rejected(raw):
    with pytest.raises(ValueError):
        domain.normalise_phone(raw)


def test_licence_normalised():
    assert domain.normalise_licence("mh12-2015 0012345") == "MH1220150012345"


@pytest.mark.parametrize("raw", ["MH122015001234", "1212201500123456", "MH12201500123X5"])
def test_invalid_licence_rejected(raw):
    with pytest.raises(ValueError):
        domain.normalise_licence(raw)
