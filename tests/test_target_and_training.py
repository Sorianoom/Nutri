"""The target with old and recent measurements, and whether VBrain says the user trained today."""

from datetime import date, timedelta

import pytest
import requests
from fastapi.testclient import TestClient

from app import closures, nutri_tools, training
from app.db import get_connection
from app.diary import MONTHS
from app.main import app
from app.profile import base_target, get_user_profile, outdated_measurement
from tests.helpers import food, plan, profile_and_metric

client = TestClient(app)
TODAY = date.today()


def _measure(days_ago: int, weight: float, fat: float) -> None:
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute(
            "INSERT INTO body_metrics (source_pdf_filename, measured_on, weight_kg, body_fat_pct) "
            "VALUES ('t', %s, %s, %s)",
            (TODAY - timedelta(days=days_ago), weight, fat),
        )


def _only_old_measurements() -> None:
    profile_and_metric()
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("DELETE FROM body_metrics")
    _measure(220, 90, 15)
    _measure(190, 86, 10)
    start = (TODAY - timedelta(days=220)).isoformat()
    plan([("Dia 1", "comida", "Arroz", 700, food("Arroz", 350))], start)


def test_old_measurements_use_the_formula_and_say_so_everywhere():
    _only_old_measurements()
    old = TODAY - timedelta(days=190)
    assert base_target(get_user_profile())["method_label"] == "mifflin"
    assert outdated_measurement(TODAY) == old
    assert f"{old.day} de {MONTHS[old.month - 1]}" in client.get("/").text
    assert "Tu última medida es del" in client.get("/ajustes").text
    assert old.isoformat() in nutri_tools.profile_and_target()["note"]


def test_weighing_again_after_months_does_not_bring_the_old_plan_back():
    _only_old_measurements()
    _measure(0, 88, 14)
    assert base_target(get_user_profile())["method_label"] == "mifflin"
    assert outdated_measurement(TODAY) is None and "Tu última medida es del" not in client.get("/").text


def test_recent_measurements_use_the_real_balance():
    profile_and_metric()
    _measure(30, 86, 10)
    plan([("Dia 1", "comida", "Arroz", 800, food("Arroz", 350))], (TODAY - timedelta(days=30)).isoformat())
    target = base_target(get_user_profile())
    assert target["method_label"] == "real" and target["kcal"] == 2240  # 2800 eaten, same fat, −20 %


def test_closed_days_are_read_from_the_database():
    profile_and_metric()
    _measure(30, 86, 10)
    target = {"kcal": 2000.0, "protein_g": 1.0, "carbs_g": 1.0, "fat_g": 1.0}
    for n in range(1, 31):
        closures.close_day(
            TODAY - timedelta(days=n), target
        )  # nothing logged: 0 kcal, but it proves the source
    with get_connection() as conn, conn.cursor() as cur:
        cur.execute("UPDATE closed_days SET totals = totals || '{\"kcal\": 3000}'")
    assert base_target(get_user_profile())["kcal"] == 2400


class _Reply:
    def __init__(self, data):
        self.data = data

    def json(self):
        return self.data


def _vbrain(monkeypatch, data) -> None:
    def get(url, timeout):
        assert url == "http://vbrain.test/api/m/habitos"
        if isinstance(data, Exception):
            raise data
        return _Reply(data)

    monkeypatch.setenv("NUTRI_VBRAIN_URL", "http://vbrain.test/")
    monkeypatch.setattr(training.requests, "get", get)


def _habits(done: bool, private: bool = False, day: date = TODAY) -> dict:
    habit = {"slug": "gimnasio", "done_today": done, "private": private}
    return {"today": day.isoformat(), "habits": [{"slug": "leer"}, habit]}


@pytest.mark.parametrize(
    "data, expected",
    [
        (_habits(True), True),
        (_habits(False), False),
        (_habits(True, private=True), None),
        (_habits(True, day=TODAY - timedelta(days=1)), None),
        ({"today": TODAY.isoformat(), "habits": []}, None),
        ({"detail": "error"}, None),
        ([], None),
        (requests.ConnectionError(), None),
    ],
)
def test_trained_today_comes_from_vbrain_or_is_unknown(monkeypatch, data, expected):
    _vbrain(monkeypatch, data)
    assert training.trained_today() is expected


def test_nutri_knows_it_and_the_target_does_not_change(monkeypatch):
    profile_and_metric()
    monkeypatch.delenv("NUTRI_VBRAIN_URL", raising=False)
    before = nutri_tools.today()
    assert "entreno_hoy" not in before
    _vbrain(monkeypatch, _habits(True))
    after = nutri_tools.today()
    assert after["entreno_hoy"] == "sí" and after["target"] == before["target"]
    _vbrain(monkeypatch, _habits(False))
    assert nutri_tools.today()["entreno_hoy"] == "todavía no consta"


def test_a_weight_without_body_fat_is_enough_for_the_formula():
    _only_old_measurements()
    before = base_target(get_user_profile())
    data = {"weight_kg": "93", "body_fat_pct": "", "measured_on": TODAY.isoformat()}
    assert client.post("/progreso/medida", data=data, follow_redirects=False).status_code == 303
    after = base_target(get_user_profile())
    assert after["method_label"] == "mifflin" and after["protein_g"] == 205 and after["kcal"] > before["kcal"]
    assert outdated_measurement(TODAY) is None and client.get("/progreso").status_code == 200
