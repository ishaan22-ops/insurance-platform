from datetime import UTC, date, datetime
from decimal import Decimal

import pytest

from app import domain
from app.domain import CoverageType, VehicleType
from insurance_common.errors import BusinessRuleViolation

pytestmark = pytest.mark.unit

CAR, BIKE = VehicleType.PRIVATE_CAR, VehicleType.TWO_WHEELER
COMP, TP_ONLY = CoverageType.COMPREHENSIVE, CoverageType.THIRD_PARTY_ONLY
D = Decimal


def premium(vehicle=CAR, cc=1197, price="700000", coverage=COMP, cfy=1, age=2):
    return domain.calculate_premium(vehicle, cc, D(price), coverage, cfy, age)


def test_ps_tc_01_premium_matches_hand_calculation():
    # IDV 700000 x 0.80 = 560000.00; OD 560000 x 3.283% = 18384.80; NCB 20% = 3676.96
    # net = 18384.80 - 3676.96 + 3416 = 18123.84; GST 18% = 3262.29; total 21386.13
    p = premium()
    assert p.idv == D("560000.00")
    assert p.own_damage_premium == D("18384.80")
    assert p.ncb_percent == 20
    assert p.ncb_discount == D("3676.96")
    assert p.third_party_premium == D("3416.00")
    assert p.net_premium == D("18123.84")
    assert p.gst == D("3262.29")
    assert p.total_premium == D("21386.13")


def test_ps_tc_01_api_spec_example_is_correct():
    p = premium(price="500000", age=0)
    assert (p.idv, p.own_damage_premium, p.ncb_discount) == (
        D("475000.00"),
        D("15594.25"),
        D("3118.85"),
    )
    assert (p.net_premium, p.gst, p.total_premium) == (D("15891.40"), D("2860.45"), D("18751.85"))


@pytest.mark.parametrize(
    ("age", "idv"),
    [
        (0, "950000"),
        (1, "850000"),
        (2, "800000"),
        (3, "700000"),
        (4, "600000"),
        (5, "500000"),
        (15, "500000"),
    ],
)
def test_ps_tc_02_depreciation_table(age, idv):
    assert premium(price="1000000", age=age).idv == D(idv)


@pytest.mark.parametrize(
    ("vehicle", "cc", "od_rate", "tp"),
    [
        (CAR, 1000, "0.03127", "2094"),
        (CAR, 1001, "0.03283", "3416"),
        (CAR, 1500, "0.03283", "3416"),
        (CAR, 1501, "0.03440", "7897"),
        (BIKE, 75, "0.01708", "538"),
        (BIKE, 76, "0.01708", "714"),
        (BIKE, 150, "0.01708", "714"),
        (BIKE, 151, "0.01793", "1366"),
        (BIKE, 350, "0.01793", "1366"),
        (BIKE, 351, "0.01879", "2804"),
    ],
)
def test_ps_tc_03_engine_slab_boundaries(vehicle, cc, od_rate, tp):
    p = premium(vehicle=vehicle, cc=cc, price="100000", age=0, cfy=0)
    assert p.own_damage_premium == domain.money(D("95000") * D(od_rate))
    assert p.third_party_premium == D(tp)


@pytest.mark.parametrize(
    ("years", "ncb"), [(0, 0), (1, 20), (2, 25), (3, 35), (4, 45), (5, 50), (50, 50)]
)
def test_ps_tc_04_ncb_table(years, ncb):
    assert domain.ncb_percent(years) == ncb


def test_ps_tc_05_third_party_only_charges_only_tp():
    p = premium(coverage=TP_ONLY, cfy=5)
    assert (p.idv, p.own_damage_premium, p.ncb_discount, p.ncb_percent) == (
        D("0.00"),
        D("0.00"),
        D("0.00"),
        0,
    )
    assert p.net_premium == D("3416.00")
    assert p.total_premium == D("4030.88")


@pytest.mark.parametrize(
    ("start", "end"),
    [
        (date(2026, 12, 1), date(2027, 11, 30)),
        (date(2028, 2, 29), date(2029, 2, 28)),
        (date(2027, 3, 1), date(2028, 2, 29)),
    ],
)
def test_ps_tc_06_term_end(start, end):
    assert domain.term_end(start) == end


@pytest.mark.parametrize(("year", "ok"), [(2011, True), (2026, True), (2010, False), (2027, False)])
def test_ps_tc_07_vehicle_age_limits(year, ok):
    if ok:
        domain.vehicle_age(year, date(2026, 12, 1))
    else:
        with pytest.raises(BusinessRuleViolation) as exc:
            domain.vehicle_age(year, date(2026, 12, 1))
        assert exc.value.code == "VEHICLE_AGE_NOT_INSURABLE"


TODAY = date(2026, 12, 1)


@pytest.mark.parametrize(
    ("start", "ok"),
    [
        (TODAY, True),
        (date(2026, 12, 31), True),
        (date(2026, 11, 30), False),
        (date(2027, 1, 1), False),
    ],
)
def test_ps_tc_08_start_date_window(start, ok):
    if ok:
        domain.check_start_date(start, TODAY)
    else:
        with pytest.raises(BusinessRuleViolation) as exc:
            domain.check_start_date(start, TODAY)
        assert exc.value.code == "INVALID_START_DATE"


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("mh12ab1234", "MH12AB1234"),
        ("MH 12 AB 1234", "MH12AB1234"),
        ("DL-3C-1234", "DL3C1234"),
        ("ka011234", "KA011234"),
        ("22BH1234AA", "22BH1234AA"),
    ],
)
def test_ps_tc_09_registration_normalised(raw, expected):
    assert domain.normalise_registration(raw) == expected


@pytest.mark.parametrize("raw", ["M12AB1234", "MH12ABCD1234", "MH12AB123", "22BH12AA", "1234"])
def test_ps_tc_09_invalid_registration(raw):
    with pytest.raises(ValueError):
        domain.normalise_registration(raw)


def test_business_date_is_ist():
    # 20:00 UTC on 30 Nov is 01:30 IST on 1 Dec
    assert domain.business_date(datetime(2026, 11, 30, 20, 0, tzinfo=UTC)) == date(2026, 12, 1)


def test_effective_status():
    assert domain.effective_status("ACTIVE", date(2026, 12, 1), date(2026, 12, 1)) == "ACTIVE"
    assert domain.effective_status("ACTIVE", date(2026, 11, 30), date(2026, 12, 1)) == "EXPIRED"
    assert domain.effective_status("CANCELLED", date(2027, 1, 1), date(2026, 12, 1)) == "CANCELLED"
