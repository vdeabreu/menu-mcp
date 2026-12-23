"""Public web page and JSON API."""

from datetime import date, datetime
from zoneinfo import ZoneInfo

import pytest
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from menu_mcp import web
from menu_mcp.db import MenuDB
from menu_mcp.store import Store

NOW = datetime(2027, 1, 4, 10, 0, tzinfo=ZoneInfo("Europe/Paris"))  # a Monday


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(web, "now", lambda: NOW)
    monkeypatch.setenv("PAGE_LANG", "fr")
    db = MenuDB(Store(tmp_path / "db.sqlite").db)
    recipe = db.save_recipe({
        "name": "Gratin <b>dauphinois</b>", "servings": 4, "steps": "Éplucher\nCuire",
        "ingredients": [{"name": "Pommes de terre", "quantity": 1, "unit": "kg"}],
        "source_url": "https://example.com/gratin",
    })
    db.set_meal(date(2027, 1, 4), "lunch", recipe["id"], "", 3, "les filles sont là")
    db.set_meal(date(2027, 1, 4), "dinner", None, "Restes", 2, "")
    db.commit()
    w = web.Web(db)
    app = Starlette(routes=[
        Route("/", w.week_page), Route("/recipe/{id:int}", w.recipe_page),
        Route("/api/next", w.api_next), Route("/api/today", w.api_today), Route("/api/week", w.api_week),
    ])
    test_client = TestClient(app)
    test_client.db = db
    return test_client


def test_week_page_escapes_and_highlights(client):
    r = client.get("/")
    assert r.status_code == 200
    assert "Semaine du 4 janvier" in r.text
    assert "Gratin &lt;b&gt;dauphinois&lt;/b&gt;" in r.text and "<b>dauphinois" not in r.text
    assert 'class="hero"' in r.text and "3 pers." in r.text and "les filles sont là" in r.text
    assert "script-src" not in r.headers["content-security-policy"]
    assert "frame-ancestors 'none'" in r.headers["content-security-policy"]


def test_other_week_and_bad_param(client):
    assert "Semaine du 11 janvier" in client.get("/?week=2027-01-13").text
    assert client.get("/?week=garbage").status_code == 200


def test_recipe_page(client):
    r = client.get("/recipe/1")
    assert "<li>1 kg Pommes de terre</li>" in r.text and "<li>Cuire</li>" in r.text
    assert client.get("/recipe/99").status_code == 404


def test_api(client):
    assert client.get("/api/next").json()["dish"] == "Gratin <b>dauphinois</b>"
    today = client.get("/api/today").json()
    assert today["weekday"] == "monday" and [m["dish"] for m in today["meals"]][1] == "Restes"
    assert len(client.get("/api/week?start=2027-01-06").json()["meals"]) == 2



def test_draft_banner(client):
    assert "en attente de validation" not in client.get("/").text
    client.db.set_week_status(date(2027, 1, 4), "draft")
    page = client.get("/").text
    assert "Brouillon" in page and "en attente de validation" in page
    client.db.set_week_status(date(2027, 1, 4), "validated")
    assert "en attente de validation" not in client.get("/").text


@pytest.mark.parametrize("path", ["/?week=0001-01-01", "/?week=9999-12-31", "/api/week?start=9999-12-31"])
def test_extreme_dates_fall_back_to_this_week(client, path):
    assert client.get(path).status_code == 200


def test_huge_recipe_id_is_not_found(client):
    assert client.get("/recipe/99999999999999999999").status_code == 404


def test_zero_covers_not_shown(client):
    client.db.set_meal(date(2027, 1, 5), "lunch", None, "Resto", 0, "")
    client.db.commit()
    assert "0 pers." not in client.get("/").text


def test_shopped_label(client):
    client.db.set_week_status(date(2027, 1, 4), "shopped")
    assert "Liste de courses synchronisée" in client.get("/").text
