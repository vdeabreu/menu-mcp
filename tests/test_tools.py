"""Tools against a temporary database."""

import asyncio
import json
from datetime import date

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError

from menu_mcp import tools
from menu_mcp.db import MenuDB, format_quantity, normalize
from menu_mcp.store import Store

MONDAY = "2027-01-04"

GRATIN = {
    "name": "Gratin dauphinois",
    "servings": 4,
    "ingredients": [
        {"name": "Pommes de terre", "quantity": 1, "unit": "kg"},
        {"name": "Crème", "quantity": 40, "unit": "cl"},
        {"name": "Oeufs", "quantity": 3},
        {"name": "Sel", "pantry": True},
    ],
    "tags": ["hiver"],
}
OMELETTE = {
    "name": "Omelette",
    "servings": 2,
    "ingredients": [{"name": "Œuf", "quantity": 4}, {"name": "Ciboulette"}, {"name": "sel", "pantry": True}],
}


@pytest.fixture
def call(tmp_path):
    db = MenuDB(Store(tmp_path / "db.sqlite").db)
    mcp = MCPServer("test")
    tools.register(mcp, db)

    def call(tool_name, **args):
        result = asyncio.run(mcp.call_tool(tool_name, args))
        if result.structured_content is not None:
            return result.structured_content.get("result", result.structured_content)
        return json.loads(result.content[0].text)

    return call


def test_preferences_defaults_and_partial_update(call):
    prefs = call("get_preferences")
    assert prefs["slots"]["wednesday"] == ["lunch", "dinner"]
    prefs = call("set_preferences", slots={"wednesday": ["dinner"]}, covers={"weekday_lunch": 2, "weekend_dinner": 4})
    assert prefs["slots"]["wednesday"] == ["dinner"]
    assert prefs["slots"]["monday"] == ["lunch", "dinner"]
    assert prefs["covers"] == {"weekday_lunch": 2, "weekday_dinner": 2, "weekend_lunch": 2, "weekend_dinner": 4}
    assert call("get_preferences")["covers"]["weekend_dinner"] == 4


def test_plan_shows_slots_to_fill_with_default_covers(call):
    call("set_preferences", slots={"wednesday": ["dinner"]}, covers={"weekend_lunch": 5})
    days = call("get_plan", start=MONDAY)["days"]
    assert [d["weekday"] for d in days][0] == "monday"
    assert [t["slot"] for t in days[2]["to_plan"]] == ["dinner"]
    assert days[5]["to_plan"][0] == {"slot": "lunch", "default_covers": 5}


def test_recipe_crud_and_duplicate_name(call):
    saved = call("save_recipe", recipe=GRATIN)
    assert saved["id"] == 1 and saved["ingredients"][3]["pantry"] is True
    with pytest.raises(ToolError, match="already exists"):
        call("save_recipe", recipe={**GRATIN, "name": "gratin DAUPHINOIS"})
    updated = call("save_recipe", recipe={**GRATIN, "servings": 6}, id=1)
    assert updated["servings"] == 6
    assert call("get_recipe", recipe="gratin dauphinois")["id"] == 1
    assert [r["name"] for r in call("list_recipes", tag="Hiver")] == ["Gratin dauphinois"]
    assert call("list_recipes", query="omelette") == []
    call("delete_recipe", recipe=1)
    with pytest.raises(ToolError, match="No recipe"):
        call("get_recipe", recipe=1)


def test_set_meals_defaults_covers_and_is_all_or_nothing(call):
    call("set_preferences", covers={"weekday_dinner": 3})
    call("save_recipe", recipe=GRATIN)
    out = call("set_meals", meals=[{"date": MONDAY, "slot": "dinner", "recipe": "Gratin dauphinois"}])
    assert out["saved"][0]["covers"] == 3
    with pytest.raises(ToolError, match="No recipe"):
        call("set_meals", meals=[
            {"date": "2027-01-05", "slot": "dinner", "title": "Restes"},
            {"date": "2027-01-06", "slot": "dinner", "recipe": "Inconnue"},
        ])
    days = call("get_plan", start=MONDAY)["days"]
    assert days[1]["meals"] == []  # the first meal of the failed call was rolled back
    with pytest.raises(ToolError, match="give a recipe or a title"):
        call("set_meals", meals=[{"date": MONDAY, "slot": "lunch"}])


def test_shopping_list_scales_merges_and_skips_pantry(call):
    call("save_recipe", recipe=GRATIN)
    call("save_recipe", recipe=OMELETTE)
    call("set_meals", meals=[
        {"date": MONDAY, "slot": "dinner", "recipe": "Gratin dauphinois", "covers": 6},
        {"date": "2027-01-05", "slot": "lunch", "recipe": "Omelette", "covers": 3},
        {"date": "2027-01-05", "slot": "dinner", "title": "Restaurant"},
        {"date": "2027-01-12", "slot": "dinner", "recipe": "Omelette"},  # next week: not included
    ])
    out = call("shopping_list", start=MONDAY)
    items = {i["name"]: i["spec"] for i in out["items"]}
    assert items["Pommes de terre"] == "1.5 kg"
    assert items["Crème"] == "60 cl"
    assert items["Oeufs"] == "11"  # 4.5 + 6, eggs and œufs merged, rounded up
    assert items["Ciboulette"] == ""
    assert [p["name"] for p in out["pantry_check"]] == ["Sel"]
    assert out["meals_without_recipe"] == ["2027-01-05 dinner: Restaurant"]


def test_week_status_and_warning_after_validation(call):
    call("set_meals", meals=[{"date": MONDAY, "slot": "dinner", "title": "Pizza"}])
    out = call("set_week_status", week="2027-01-07", status="validated")
    assert (out["week"], out["status"]) == (MONDAY, "validated")
    assert call("get_plan", start=MONDAY)["weeks"] == {MONDAY: "validated"}
    out = call("set_meals", meals=[{"date": MONDAY, "slot": "lunch", "title": "Soupe"}])
    assert "already validated" in out["warning"]


def test_inputs_are_bounded(call):
    with pytest.raises(ToolError):
        call("save_recipe", recipe={**GRATIN, "name": "a\nb"})
    with pytest.raises(ToolError):
        call("set_meals", meals=[{"date": MONDAY, "slot": "brunch", "title": "x"}])
    with pytest.raises(ToolError):
        call("set_preferences", meal_times={"lunch": "25:00"})


def test_clear_meals(call):
    call("set_meals", meals=[{"date": MONDAY, "slot": "lunch", "title": "A"}, {"date": MONDAY, "slot": "dinner",
                                                                                "title": "B"}])
    assert call("clear_meals", day=MONDAY, slot="lunch") == {"removed": 1}
    assert call("clear_meals", day=MONDAY) == {"removed": 1}


def test_helpers():
    assert normalize("Œufs frais") == "oeuf frai"
    assert format_quantity(2.25, "") == "3"
    assert format_quantity(333.3, "g") == "330 g"
    assert format_quantity(0.75, "kg") == "0.75 kg"
    assert format_quantity(2.0, "l") == "2 l"
    assert format_quantity(0.04, "kg") == "0.04 kg"
    assert format_quantity(0.333, "l") == "0.33 l"


def test_next_meal(tmp_path):
    from datetime import datetime
    from zoneinfo import ZoneInfo

    db = MenuDB(Store(tmp_path / "db.sqlite").db)
    for d, slot, title in [(MONDAY, "lunch", "A"), (MONDAY, "dinner", "B"), ("2027-01-05", "dinner", "C")]:
        db.set_meal(date.fromisoformat(d), slot, None, title, 2, "")
    db.commit()
    tz = ZoneInfo("Europe/Paris")
    assert db.next_meal(datetime(2027, 1, 4, 9, 0, tzinfo=tz))["title"] == "A"
    assert db.next_meal(datetime(2027, 1, 4, 14, 0, tzinfo=tz))["title"] == "A"  # still being served
    assert db.next_meal(datetime(2027, 1, 4, 15, 0, tzinfo=tz))["title"] == "B"
    assert db.next_meal(datetime(2027, 1, 4, 23, 0, tzinfo=tz))["title"] == "C"
    assert db.next_meal(datetime(2027, 1, 6, 9, 0, tzinfo=tz)) is None


def test_validation_returns_shopping_and_shopped_is_final(call):
    call("save_recipe", recipe=OMELETTE)
    call("set_meals", meals=[{"date": MONDAY, "slot": "dinner", "recipe": "Omelette", "covers": 4}])
    out = call("set_week_status", week=MONDAY, status="validated")
    assert out["status"] == "validated" and "set_week_status" in out["next_step"]
    assert {"name": "Œuf", "spec": "8", "for": ["Omelette"]} in out["shopping"]["items"]
    assert "shopping" not in call("set_week_status", week=MONDAY, status="shopped")
    with pytest.raises(ToolError, match="already shopped"):
        call("set_week_status", week=MONDAY, status="validated")
    assert call("set_week_status", week=MONDAY, status="draft")["status"] == "draft"


def test_huge_recipe_id_is_a_clean_error(call):
    with pytest.raises(ToolError, match="No recipe"):
        call("get_recipe", recipe=2**70)
