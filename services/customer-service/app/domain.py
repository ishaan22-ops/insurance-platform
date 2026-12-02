"""Pure domain rules for customer-service. No I/O."""

import re
from datetime import date

from insurance_common.errors import AuthenticationError, BusinessRuleViolation, ConflictError

MIN_AGE = 18
MAX_AGE = 100
PASSWORD_MIN, PASSWORD_MAX = 8, 128


class EmailAlreadyRegistered(ConflictError):
    def __init__(self) -> None:
        super().__init__("An account with this email already exists", "EMAIL_ALREADY_REGISTERED")


class InvalidCredentials(AuthenticationError):
    def __init__(self) -> None:
        super().__init__("Invalid email or password", "INVALID_CREDENTIALS")


def normalise_email(email: str) -> str:
    return email.strip().lower()


def age_on(dob: date, today: date) -> int:
    return today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))


def _years_before(day: date, years: int) -> date:
    try:
        return day.replace(year=day.year - years)
    except ValueError:  # 29 Feb in a non-leap target year
        return day.replace(year=day.year - years, day=28)


def check_age(dob: date, today: date) -> None:
    """BR-CUS-02."""
    if dob > today or dob < _years_before(today, MAX_AGE):
        raise BusinessRuleViolation("Date of birth is not valid", "AGE_REQUIREMENT_NOT_MET")
    if age_on(dob, today) < MIN_AGE:
        raise BusinessRuleViolation(
            f"Customer must be at least {MIN_AGE} years old", "AGE_REQUIREMENT_NOT_MET"
        )


def check_password_strength(password: str) -> None:
    """BR-CUS-03."""
    strong = (
        PASSWORD_MIN <= len(password) <= PASSWORD_MAX
        and re.search(r"[A-Z]", password)
        and re.search(r"[a-z]", password)
        and re.search(r"[0-9]", password)
    )
    if not strong:
        raise BusinessRuleViolation(
            "Password must be 8-128 characters with upper case, lower case and a digit",
            "WEAK_PASSWORD",
        )


_PHONE_RE = re.compile(r"^(?:\+91|0)?([6-9][0-9]{9})$")
_DL_RE = re.compile(r"^[A-Z]{2}[0-9]{13}$")


def normalise_phone(raw: str) -> str:
    """BR-CUS-11. Raises ValueError so Pydantic reports it as a field error."""
    match = _PHONE_RE.match(re.sub(r"[\s-]", "", raw))
    if not match:
        raise ValueError("must be a valid Indian mobile number")
    return f"+91{match.group(1)}"


def normalise_licence(raw: str) -> str:
    """BR-CUS-12."""
    value = re.sub(r"[\s-]", "", raw).upper()
    if not _DL_RE.match(value):
        raise ValueError("must be a valid driving licence number (e.g. MH1220150012345)")
    return value
