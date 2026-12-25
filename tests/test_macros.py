from datetime import date, timedelta

import pytest

from app.macros import compute_real_tdee, mifflin_st_jeor, split_macros

START = date(2026, 1, 1)


def _day(n: int) -> date:
    return START + timedelta(days=n)


def _metric(n: int, fat_kg: float) -> dict:
    """80 kg with that much fat, n days after the start."""
    return {"measured_on": _day(n), "weight_kg": 80.0, "body_fat_pct": fat_kg / 0.8}


def _plan(n: int, kcal: float) -> dict:
    return {"valid_from": _day(n), "valid_to": None, "daily_kcal": kcal}


def test_real_tdee_is_what_was_eaten_plus_the_fat_that_went():
    # 1 kg of fat in 30 days = 9300 kcal = 310 a day on top of the 2000 eaten
    tdee = compute_real_tdee([_metric(0, 16), _metric(30, 15)], [_plan(0, 2000)], {}, _day(30))
    assert tdee == pytest.approx(2310)


def test_one_odd_fat_reading_in_the_middle_does_not_move_it():
    plans = [_plan(0, 2000), _plan(14, 2000)]
    odd = [_metric(0, 16), _metric(14, 11), _metric(28, 15)]
    assert compute_real_tdee(odd, plans, {}, _day(28)) == pytest.approx(2000 + 9300 / 28)


def test_stretches_weigh_by_their_days():
    metrics = [_metric(0, 16), _metric(30, 16), _metric(40, 16)]
    tdee = compute_real_tdee(metrics, [_plan(0, 2000), _plan(30, 2800)], {}, _day(40))
    assert tdee == pytest.approx((2000 * 30 + 2800 * 10) / 40)


@pytest.mark.parametrize(
    "metrics, today",
    [
        ([], 0),
        ([_metric(0, 16)], 0),
        ([_metric(0, 16), _metric(14, 15)], 14),  # too short
        ([_metric(0, 16), _metric(30, 15)], 66),  # too old
        ([_metric(0, 16), _metric(190, 15)], 190),  # six months without measuring
    ],
)
def test_no_real_tdee_without_recent_and_close_measurements(metrics, today):
    assert compute_real_tdee(metrics, [_plan(0, 2000)], {}, _day(today)) is None


def test_a_gap_leaves_out_what_came_before_it():
    metrics = [_metric(0, 30), _metric(100, 16), _metric(130, 15)]
    plans = [_plan(0, 2000), _plan(100, 2000)]
    assert compute_real_tdee(metrics, plans, {}, _day(130)) == pytest.approx(2310)


def test_closed_days_count_more_than_the_plan_only_when_they_cover_most_of_it():
    metrics, plans = [_metric(0, 16), _metric(30, 16)], [_plan(0, 2000)]
    assert compute_real_tdee(metrics, plans, {_day(n): 2500.0 for n in range(20)}, _day(30)) == 2500
    assert compute_real_tdee(metrics, plans, {_day(n): 2500.0 for n in range(19)}, _day(30)) == 2000
    assert compute_real_tdee(metrics, [], {}, _day(30)) is None


def test_mifflin_st_jeor_male():
    tdee = mifflin_st_jeor(age=23, sex="M", height_cm=178, weight_kg=75, activity_level="moderado")
    bmr = 10 * 75 + 6.25 * 178 - 5 * 23 + 5
    assert tdee == pytest.approx(bmr * 1.55)


def test_mifflin_st_jeor_female():
    tdee = mifflin_st_jeor(age=30, sex="F", height_cm=165, weight_kg=60, activity_level="sedentario")
    bmr = 10 * 60 + 6.25 * 165 - 5 * 30 - 161
    assert tdee == pytest.approx(bmr * 1.2)


def test_split_macros_deficit():
    result = split_macros(tdee=2500, goal="deficit", weight_kg=80)
    assert result["kcal"] == pytest.approx(2000, abs=1)
    assert result["protein_g"] == pytest.approx(176, abs=1)  # 2.2 g/kg
    assert result["fat_g"] == pytest.approx(2000 * 0.25 / 9, abs=1)
    assert result["kcal"] == pytest.approx(
        result["protein_g"] * 4 + result["carbs_g"] * 4 + result["fat_g"] * 9, abs=2
    )


def test_split_macros_maintenance_and_surplus_use_lower_protein_ratio():
    maintenance = split_macros(tdee=2500, goal="maintenance", weight_kg=80)
    surplus = split_macros(tdee=2500, goal="surplus", weight_kg=80)
    assert maintenance["kcal"] == pytest.approx(2500, abs=1)
    assert surplus["kcal"] == pytest.approx(2750, abs=1)
    assert maintenance["protein_g"] == pytest.approx(144, abs=1)  # 1.8 g/kg
    assert surplus["protein_g"] == pytest.approx(144, abs=1)
