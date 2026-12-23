"""Recipes, meal plan and preferences, in the same SQLite file as the OAuth store."""

import json
import math
import os
import sqlite3
import time
import unicodedata
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

DAYS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")
SLOTS = ("lunch", "dinner")
WEEK_STATUSES = ("draft", "validated", "shopped")
MAX_ID = 2**63 - 1  # SQLite integer range

DEFAULT_PREFERENCES = {
    # Which meals get planned, per weekday.
    "slots": {day: list(SLOTS) for day in DAYS},
    # Default number of covers; the plan can override it meal by meal.
    "covers": {"weekday_lunch": 2, "weekday_dinner": 2, "weekend_lunch": 2, "weekend_dinner": 2},
    # When each meal is served (HH:MM): the "next meal" switches about two hours after.
    "meal_times": {"lunch": "12:30", "dinner": "19:30"},
    # Free-text guidance for planning (tastes, constraints...).
    "notes": "",
}



def now() -> datetime:
    """Current time in TIMEZONE (an IANA name such as Europe/Paris; UTC when unset)."""
    return datetime.now(ZoneInfo(os.environ.get("TIMEZONE") or "UTC"))


SCHEMA = """
CREATE TABLE IF NOT EXISTS recipes (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE COLLATE NOCASE,
    servings INTEGER NOT NULL,
    ingredients TEXT NOT NULL,
    steps TEXT NOT NULL DEFAULT '',
    tags TEXT NOT NULL DEFAULT '[]',
    prep_minutes INTEGER,
    source_url TEXT NOT NULL DEFAULT '',
    notes TEXT NOT NULL DEFAULT '',
    created_at REAL NOT NULL,
    updated_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS meals (
    date TEXT NOT NULL,
    slot TEXT NOT NULL,
    recipe_id INTEGER REFERENCES recipes(id) ON DELETE SET NULL,
    title TEXT NOT NULL DEFAULT '',
    covers INTEGER NOT NULL,
    notes TEXT NOT NULL DEFAULT '',
    PRIMARY KEY (date, slot)
);
CREATE TABLE IF NOT EXISTS weeks (
    start TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    updated_at REAL NOT NULL
);
"""


def normalize(name: str) -> str:
    """Lowercase, no accents, no final plural s/x: "Tomates" and "tomate" are the same ingredient."""
    text = unicodedata.normalize("NFKD", name.strip().lower().replace("œ", "oe").replace("æ", "ae"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    words = [w[:-1] if len(w) > 3 and w[-1] in "sx" else w for w in text.split()]
    return " ".join(words)


def week_start(day: date) -> date:
    return day - timedelta(days=day.weekday())


def category(day: date, slot: str) -> str:
    return f"{'weekend' if day.weekday() >= 5 else 'weekday'}_{slot}"


def format_quantity(value: float, unit: str) -> str:
    """Quantity for a shopping list: counts are rounded up, weights and volumes kept readable."""
    if not unit:
        number = math.ceil(value - 1e-9)
    elif value >= 100:
        number = round(value / 10) * 10
    elif value >= 1:
        number = round(value, 1)
    else:
        number = float(f"{value:.2g}")  # 0.04 kg stays 0.04, not 0
    if number == int(number):
        number = int(number)
    return f"{number} {unit}".strip()


class MenuDB:
    def __init__(self, db: sqlite3.Connection):
        self.db = db
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA foreign_keys = ON")
        self.db.executescript(SCHEMA)
        self.db.commit()

    # --- preferences -------------------------------------------------------

    def preferences(self) -> dict:
        row = self.db.execute("SELECT value FROM kv WHERE kind = 'prefs' AND key = 'prefs'").fetchone()
        stored = json.loads(row[0]) if row else {}
        prefs = json.loads(json.dumps(DEFAULT_PREFERENCES))
        for key, value in stored.items():
            if isinstance(prefs.get(key), dict):
                prefs[key].update(value)
            else:
                prefs[key] = value
        return prefs

    def update_preferences(self, changes: dict) -> dict:
        prefs = self.preferences()
        for key, value in changes.items():
            if value is None:
                continue
            if isinstance(prefs.get(key), dict):
                prefs[key].update(value)
            else:
                prefs[key] = value
        self.db.execute("REPLACE INTO kv VALUES ('prefs', 'prefs', ?)", (json.dumps(prefs),))
        self.db.commit()
        return prefs

    def default_covers(self, day: date, slot: str, prefs: dict | None = None) -> int:
        return (prefs or self.preferences())["covers"][category(day, slot)]

    # --- recipes -----------------------------------------------------------

    @staticmethod
    def _recipe(row: sqlite3.Row) -> dict:
        recipe = dict(row)
        recipe["ingredients"] = json.loads(recipe["ingredients"])
        recipe["tags"] = json.loads(recipe["tags"])
        return recipe

    def find_recipe(self, ref: int | str) -> dict:
        """A recipe by id, or by name (case-insensitive)."""
        if isinstance(ref, int) or str(ref).isdigit():
            recipe_id = int(ref)
            row = None
            if 0 < recipe_id <= MAX_ID:
                row = self.db.execute("SELECT * FROM recipes WHERE id = ?", (recipe_id,)).fetchone()
        else:
            row = self.db.execute("SELECT * FROM recipes WHERE name = ?", (ref.strip(),)).fetchone()
        if not row:
            raise ValueError(f"No recipe {ref!r}. Use list_recipes to see the existing ones.")
        return self._recipe(row)

    def list_recipes(self, query: str = "", tag: str = "") -> list[dict]:
        today = now().date().isoformat()
        rows = self.db.execute(
            """SELECT r.id, r.name, r.servings, r.tags, r.prep_minutes,
                      MAX(CASE WHEN m.date <= ? THEN m.date END) AS last_served,
                      COUNT(m.date) AS times_planned
               FROM recipes r LEFT JOIN meals m ON m.recipe_id = r.id
               GROUP BY r.id ORDER BY r.name COLLATE NOCASE""",
            (today,),
        ).fetchall()
        result = []
        q, t = normalize(query), normalize(tag)
        for row in rows:
            recipe = dict(row)
            recipe["tags"] = json.loads(recipe["tags"])
            if q and q not in normalize(recipe["name"]) and not any(q in normalize(x) for x in recipe["tags"]):
                continue
            if t and t not in {normalize(x) for x in recipe["tags"]}:
                continue
            result.append(recipe)
        return result

    def save_recipe(self, data: dict, recipe_id: int | None = None) -> dict:
        stamp = time.time()
        values = {
            "name": data["name"].strip(),
            "servings": data["servings"],
            "ingredients": json.dumps(data["ingredients"], ensure_ascii=False),
            "steps": data.get("steps", ""),
            "tags": json.dumps(data.get("tags", []), ensure_ascii=False),
            "prep_minutes": data.get("prep_minutes"),
            "source_url": data.get("source_url", ""),
            "notes": data.get("notes", ""),
        }
        try:
            if recipe_id is None:
                cur = self.db.execute(
                    f"INSERT INTO recipes ({', '.join(values)}, created_at, updated_at) "
                    f"VALUES ({', '.join('?' * len(values))}, ?, ?)",
                    (*values.values(), stamp, stamp),
                )
                recipe_id = cur.lastrowid
            else:
                self.find_recipe(recipe_id)
                self.db.execute(
                    f"UPDATE recipes SET {', '.join(f'{k} = ?' for k in values)}, updated_at = ? WHERE id = ?",
                    (*values.values(), stamp, recipe_id),
                )
        except sqlite3.IntegrityError as e:
            self.db.rollback()
            raise ValueError(f"A recipe named {values['name']!r} already exists (pass its id to update it).") from e
        self.db.commit()
        return self.find_recipe(recipe_id)

    def delete_recipe(self, ref: int | str) -> dict:
        recipe = self.find_recipe(ref)
        self.db.execute("DELETE FROM recipes WHERE id = ?", (recipe["id"],))
        self.db.commit()
        return {"deleted": recipe["name"]}

    # --- plan --------------------------------------------------------------

    def meals(self, start: date, days: int) -> list[dict]:
        end = start + timedelta(days=days - 1)
        rows = self.db.execute(
            """SELECT m.date, m.slot, m.recipe_id, r.name AS recipe, m.title, m.covers, m.notes
               FROM meals m LEFT JOIN recipes r ON r.id = m.recipe_id
               WHERE m.date BETWEEN ? AND ? ORDER BY m.date, CASE m.slot WHEN 'lunch' THEN 0 ELSE 1 END""",
            (start.isoformat(), end.isoformat()),
        ).fetchall()
        return [dict(r) for r in rows]

    def plan(self, start: date, days: int = 7) -> dict:
        """Each day with its planned meals and the slots the preferences expect but nothing fills yet."""
        prefs = self.preferences()
        planned = {(m["date"], m["slot"]): m for m in self.meals(start, days)}
        result = []
        for i in range(days):
            day = start + timedelta(days=i)
            entry = {"date": day.isoformat(), "weekday": DAYS[day.weekday()], "meals": [], "to_plan": []}
            for slot in SLOTS:
                meal = planned.get((day.isoformat(), slot))
                if meal:
                    entry["meals"].append({k: v for k, v in meal.items() if k != "date"})
                elif slot in prefs["slots"].get(DAYS[day.weekday()], []):
                    entry["to_plan"].append({"slot": slot, "default_covers": self.default_covers(day, slot, prefs)})
            result.append(entry)
        weeks = sorted({week_start(start + timedelta(days=i)).isoformat() for i in range(days)})
        return {"days": result, "weeks": {w: self.week_status(date.fromisoformat(w)) for w in weeks}}

    def set_meal(self, day: date, slot: str, recipe: int | str | None, title: str, covers: int | None,
                 notes: str) -> dict:
        if slot not in SLOTS:
            raise ValueError(f"slot must be one of {', '.join(SLOTS)}")
        recipe_id = self.find_recipe(recipe)["id"] if recipe not in (None, "") else None
        if recipe_id is None and not title.strip():
            raise ValueError(f"{day} {slot}: give a recipe or a title (e.g. \"Leftovers\", \"Restaurant\").")
        covers = covers if covers is not None else self.default_covers(day, slot)
        self.db.execute(
            "REPLACE INTO meals (date, slot, recipe_id, title, covers, notes) VALUES (?, ?, ?, ?, ?, ?)",
            (day.isoformat(), slot, recipe_id, title.strip(), covers, notes.strip()),
        )
        return {"date": day.isoformat(), "slot": slot, "recipe_id": recipe_id, "title": title, "covers": covers}

    def clear_meals(self, day: date, slot: str | None) -> int:
        if slot:
            cur = self.db.execute("DELETE FROM meals WHERE date = ? AND slot = ?", (day.isoformat(), slot))
        else:
            cur = self.db.execute("DELETE FROM meals WHERE date = ?", (day.isoformat(),))
        self.db.commit()
        return cur.rowcount

    def commit(self) -> None:
        self.db.commit()

    def rollback(self) -> None:
        self.db.rollback()

    def week_status(self, start: date) -> str | None:
        row = self.db.execute("SELECT status FROM weeks WHERE start = ?", (week_start(start).isoformat(),)).fetchone()
        return row[0] if row else None

    def set_week_status(self, start: date, status: str) -> dict:
        if status not in WEEK_STATUSES:
            raise ValueError(f"status must be one of {', '.join(WEEK_STATUSES)}")
        monday = week_start(start).isoformat()
        self.db.execute("REPLACE INTO weeks VALUES (?, ?, ?)", (monday, status, time.time()))
        self.db.commit()
        return {"week": monday, "status": status}

    # --- shopping ----------------------------------------------------------

    def shopping_list(self, start: date, days: int = 7) -> dict:
        """Ingredients of the planned meals, scaled to their covers and summed by name and unit."""
        totals: dict[tuple[str, str], dict] = {}
        pantry: dict[str, dict] = {}
        no_recipe = []
        for meal in self.meals(start, days):
            label = f"{meal['date']} {meal['slot']}"
            if meal["recipe_id"] is None:
                no_recipe.append(f"{label}: {meal['title']}")
                continue
            recipe = self.find_recipe(meal["recipe_id"])
            factor = meal["covers"] / recipe["servings"]
            for ing in recipe["ingredients"]:
                key = normalize(ing["name"])
                if ing.get("pantry"):
                    pantry.setdefault(key, {"name": ing["name"], "for": []})["for"].append(recipe["name"])
                    continue
                unit = (ing.get("unit") or "").strip()
                entry = totals.setdefault((key, unit), {"name": ing["name"], "unit": unit, "qty": 0.0,
                                                         "unquantified": False, "for": []})
                if ing.get("quantity") is None:
                    entry["unquantified"] = True
                else:
                    entry["qty"] += ing["quantity"] * factor
                if recipe["name"] not in entry["for"]:
                    entry["for"].append(recipe["name"])
        items: dict[str, dict] = {}
        for (key, _), e in sorted(totals.items()):
            spec = format_quantity(e["qty"], e["unit"]) if e["qty"] else ""
            if key in items:  # same ingredient in two units: one Bring item, both quantities
                item = items[key]
                item["spec"] = " + ".join(s for s in (item["spec"], spec) if s)
                item["for"] += [r for r in e["for"] if r not in item["for"]]
            else:
                items[key] = {"name": e["name"], "spec": spec, "for": e["for"]}
        return {
            "items": list(items.values()),
            "pantry_check": list(pantry.values()),
            "meals_without_recipe": no_recipe,
        }

    # --- display -----------------------------------------------------------

    def next_meal(self, now: datetime) -> dict | None:
        """The meal being served or coming next (a meal stays current until two hours after its time)."""
        prefs = self.preferences()
        for meal in self.meals(now.date() - timedelta(days=1), 15):
            hour, minute = (int(x) for x in prefs["meal_times"][meal["slot"]].split(":"))
            served = datetime.fromisoformat(meal["date"]).replace(hour=hour, minute=minute, tzinfo=now.tzinfo)
            if served + timedelta(hours=2) > now:
                return {**meal, "time": prefs["meal_times"][meal["slot"]]}
        return None
