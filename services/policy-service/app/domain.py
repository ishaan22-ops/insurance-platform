"""Pure policy rules and premium calculation (specs/business-rules.md). No I/O."""

import re
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from enum import StrEnum

from insurance_common.errors import BusinessRuleViolation, ConflictError, NotFoundError
from insurance_common.time import IST, business_date  # noqa: F401 - re-exported for callers

MAX_VEHICLE_AGE = 15
START_WINDOW_DAYS = 30
RENEW_BEFORE_END_DAYS = 30
RENEWAL_GRACE_DAYS = 90
GST_RATE = Decimal("0.18")


class VehicleType(StrEnum):
    PRIVATE_CAR = "PRIVATE_CAR"
    TWO_WHEELER = "TWO_WHEELER"


class CoverageType(StrEnum):
    COMPREHENSIVE = "COMPREHENSIVE"
    THIRD_PARTY_ONLY = "THIRD_PARTY_ONLY"


class PolicyStatus(StrEnum):
    ACTIVE = "ACTIVE"
    EXPIRED = "EXPIRED"
    CANCELLED = "CANCELLED"


# --- errors --------------------------------------------------------------------------


class PolicyNotFound(NotFoundError):
    def __init__(self) -> None:
        super().__init__("Policy not found", "POLICY_NOT_FOUND")


class VehicleAlreadyInsured(ConflictError):
    def __init__(self) -> None:
        super().__init__("This vehicle already has a live policy", "VEHICLE_ALREADY_INSURED")


def rule(code: str, message: str) -> BusinessRuleViolation:
    return BusinessRuleViolation(message, code)


# --- dates ---------------------------------------------------------------------------


def term_end(start: date) -> date:
    """BR-POL-03: start + 1 year - 1 day; a 29 Feb start rolls to 1 Mar, so it ends 28 Feb."""
    try:
        anniversary = start.replace(year=start.year + 1)
    except ValueError:
        anniversary = date(start.year + 1, 3, 1)
    return anniversary - timedelta(days=1)


def check_start_date(start: date, today: date) -> None:
    """BR-POL-05."""
    if not today <= start <= today + timedelta(days=START_WINDOW_DAYS):
        raise rule("INVALID_START_DATE", f"Start date must be within {START_WINDOW_DAYS} days")


def effective_status(stored: str, latest_end: date, today: date) -> PolicyStatus:
    """BR-POL-04."""
    if stored == PolicyStatus.CANCELLED:
        return PolicyStatus.CANCELLED
    return PolicyStatus.EXPIRED if today > latest_end else PolicyStatus.ACTIVE


# --- vehicle -------------------------------------------------------------------------

_REG_STANDARD = re.compile(r"^[A-Z]{2}[0-9]{1,2}[A-Z]{0,3}[0-9]{4}$")
_REG_BH = re.compile(r"^[0-9]{2}BH[0-9]{4}[A-Z]{1,2}$")


def normalise_registration(raw: str) -> str:
    """BR-POL-13. Raises ValueError so Pydantic reports a field error."""
    value = re.sub(r"[\s-]", "", raw).upper()
    if not (_REG_STANDARD.match(value) or _REG_BH.match(value)):
        raise ValueError("must be a valid Indian registration number (e.g. MH12AB1234)")
    return value


def vehicle_age(manufacture_year: int, start: date) -> int:
    """BR-POL-14."""
    age = start.year - manufacture_year
    if not 0 <= age <= MAX_VEHICLE_AGE:
        raise rule(
            "VEHICLE_AGE_NOT_INSURABLE",
            f"Vehicle age must be between 0 and {MAX_VEHICLE_AGE} years at policy start",
        )
    return age


# --- premium (BR-POL-16) -------------------------------------------------------------

_DEPRECIATION = [Decimal(x) for x in ("0.05", "0.15", "0.20", "0.30", "0.40", "0.50")]
_NCB = [0, 20, 25, 35, 45, 50]
# (upper engine_cc bound inclusive, value); None = no upper bound
_OD_RATES = {
    VehicleType.PRIVATE_CAR: [(1000, "0.03127"), (1500, "0.03283"), (None, "0.03440")],
    VehicleType.TWO_WHEELER: [(150, "0.01708"), (350, "0.01793"), (None, "0.01879")],
}
_TP_PREMIUM = {
    VehicleType.PRIVATE_CAR: [(1000, "2094"), (1500, "3416"), (None, "7897")],
    VehicleType.TWO_WHEELER: [(75, "538"), (150, "714"), (350, "1366"), (None, "2804")],
}


def money(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _slab(table: list[tuple[int | None, str]], engine_cc: int) -> Decimal:
    for upper, value in table:
        if upper is None or engine_cc <= upper:
            return Decimal(value)
    raise AssertionError("slab table must end with an open bound")


def ncb_percent(claim_free_years: int) -> int:
    return _NCB[min(claim_free_years, len(_NCB) - 1)]


@dataclass(frozen=True)
class Premium:
    idv: Decimal
    own_damage_premium: Decimal
    ncb_percent: int
    ncb_discount: Decimal
    third_party_premium: Decimal
    net_premium: Decimal
    gst: Decimal
    total_premium: Decimal


def calculate_premium(
    vehicle_type: VehicleType,
    engine_cc: int,
    ex_showroom_price: Decimal,
    coverage: CoverageType,
    claim_free_years: int,
    age: int,
) -> Premium:
    comprehensive = coverage == CoverageType.COMPREHENSIVE
    depreciation = _DEPRECIATION[min(age, len(_DEPRECIATION) - 1)]
    idv = money(ex_showroom_price * (1 - depreciation)) if comprehensive else Decimal("0.00")
    od = money(idv * _slab(_OD_RATES[vehicle_type], engine_cc))
    ncb = ncb_percent(claim_free_years) if comprehensive else 0
    ncb_discount = money(od * ncb / 100)
    tp = money(_slab(_TP_PREMIUM[vehicle_type], engine_cc))
    net = od - ncb_discount + tp
    gst = money(net * GST_RATE)
    return Premium(
        idv=idv,
        own_damage_premium=od,
        ncb_percent=ncb,
        ncb_discount=ncb_discount,
        third_party_premium=tp,
        net_premium=net,
        gst=gst,
        total_premium=net + gst,
    )
