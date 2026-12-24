"""Public, read-only web page of the meal plan, a small JSON API for widgets, and recipe votes.

Everyone sees the same read-only page. A household member's personal link (/vote/<key>, see
voters.py) shows the same page with like / dislike buttons under each recipe; it can be bookmarked,
and it also sets a cookie so the plain page recognises them in that browser.
"""

import html
import os
from datetime import date, timedelta
from pathlib import Path
from urllib.parse import urlsplit

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from .db import DAYS, MenuDB, now, week_start

HEADERS = {
    "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src 'self' data:; "
    "frame-ancestors 'none'; base-uri 'none'; form-action 'self'",
    "X-Content-Type-Options": "nosniff",
    # same-origin, not no-referrer: with no-referrer, browsers send "Origin: null" on the vote form and the
    # Origin check below would refuse every vote. Other sites still get no referrer.
    "Referrer-Policy": "same-origin",
    # Voters see their buttons: the page depends on the cookie, keep it out of shared caches.
    "Cache-Control": "private, no-cache",
    "Vary": "Cookie",
}
STATIC = Path(__file__).parent / "static"
ICONS = ("apple-touch-icon.png", "icon-512.png", "favicon.png")
COOKIE = "menu_voter"
COOKIE_MAX_AGE = 2 * 365 * 24 * 3600
VOTE_ICONS = {1: "👍", -1: "👎"}

STRINGS = {
    "en": {
        "title": "Menu", "week": "Week of {d}", "prev": "← Previous", "next": "Next →", "this_week": "This week",
        "lunch": "Lunch", "dinner": "Dinner", "covers": "{n} p.", "nothing": "Nothing planned",
        "next_meal": "Next meal", "today": "Today", "servings": "Serves {n}", "minutes": "{n} min",
        "ingredients": "Ingredients", "steps": "Method", "source": "Source", "back": "← Back to the plan",
        "status": {"draft": "Draft", "validated": "Validated", "shopped": "Shopping list synced"},
        "days": ["Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"],
        "months": ["January", "February", "March", "April", "May", "June", "July", "August", "September",
                   "October", "November", "December"],
        "not_found": "Recipe not found",
        "draft_banner": "Proposal awaiting approval: these meals may still change.",
        "like": "I like it", "dislike": "I don't like it", "voting_as": "Voting as {n}",
        "bad_link": "This voting link isn't valid (any more).",
        "my_link": "My voting link", "my_link_hint": "bookmark it to be recognised in any browser",
    },
    "fr": {
        "title": "Menus", "week": "Semaine du {d}", "prev": "← Précédente", "next": "Suivante →",
        "this_week": "Cette semaine", "lunch": "Midi", "dinner": "Soir", "covers": "{n} pers.",
        "nothing": "Rien de prévu", "next_meal": "Prochain repas", "today": "Aujourd'hui",
        "servings": "Pour {n}", "minutes": "{n} min", "ingredients": "Ingrédients", "steps": "Préparation",
        "source": "Source", "back": "← Retour au planning",
        "status": {"draft": "Brouillon", "validated": "Validé", "shopped": "Liste de courses synchronisée"},
        "days": ["Lundi", "Mardi", "Mercredi", "Jeudi", "Vendredi", "Samedi", "Dimanche"],
        "months": ["janvier", "février", "mars", "avril", "mai", "juin", "juillet", "août", "septembre",
                   "octobre", "novembre", "décembre"],
        "not_found": "Recette introuvable",
        "draft_banner": "Proposition en attente de validation : ces repas peuvent encore changer.",
        "like": "J'aime", "dislike": "Je n'aime pas", "voting_as": "Vous votez en tant que {n}",
        "bad_link": "Ce lien de vote n'est pas (ou plus) valide.",
        "my_link": "Mon lien de vote",
        "my_link_hint": "à mettre en favori pour être reconnu dans n'importe quel navigateur",
    },
}

CSS = """
:root{--bg:#f7f5f0;--card:#fff;--ink:#1f1d1a;--muted:#6b665d;--line:#e6e1d6;--accent:#c4572a;--soft:#f6e6dc}
@media (prefers-color-scheme:dark){:root{--bg:#171614;--card:#211f1c;--ink:#efebe3;--muted:#a39d92;
--line:#34302a;--accent:#ec8a5c;--soft:#3a2a21}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);
font:16px/1.45 system-ui,-apple-system,"Segoe UI",sans-serif}
main{max-width:860px;margin:0 auto;padding:20px 16px 48px}
a{color:inherit}h1{font-size:1.6rem;margin:0}h2{font-size:1.1rem;margin:0 0 8px}
.top{display:flex;justify-content:space-between;align-items:baseline;gap:12px;flex-wrap:wrap;margin-bottom:16px}
.nav{display:flex;gap:12px;font-size:.9rem;color:var(--muted)}.nav a{text-decoration:none}
.badge{font-size:.75rem;padding:2px 8px;border-radius:99px;background:var(--soft);color:var(--accent);
margin-left:8px;vertical-align:middle}
.hero{background:var(--accent);color:#fff;border-radius:14px;padding:16px 18px;margin-bottom:18px}
.hero small{opacity:.85;text-transform:uppercase;letter-spacing:.06em;font-size:.72rem}
.hero .dish{font-size:1.35rem;font-weight:650;margin-top:2px}.hero a{color:#fff}
.days{display:grid;gap:10px}
.day{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:12px 14px;
display:grid;grid-template-columns:110px 1fr 1fr;gap:12px;align-items:start}
.day.today{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent)}
.day .name{font-weight:650}.day .name small{display:block;font-weight:400;color:var(--muted);font-size:.8rem}
.meal small{display:block;color:var(--muted);font-size:.72rem;text-transform:uppercase;letter-spacing:.05em}
.meal .dish{font-weight:550}.meal .meta{color:var(--muted);font-size:.82rem}.meal.empty .dish{color:var(--muted);
font-weight:400}.meal.next .dish{color:var(--accent)}
@media (max-width:600px){.day{grid-template-columns:1fr 1fr}.day .name{grid-column:1/-1}}
.recipe{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:18px}
.recipe ul{padding-left:20px}.recipe ol{padding-left:22px}.recipe li{margin:3px 0}
.draft{border:1px dashed var(--accent);color:var(--accent);background:var(--soft);border-radius:12px;
padding:10px 14px;margin-bottom:14px;font-size:.92rem}
.vote{display:flex;align-items:center;gap:6px;margin-top:6px;flex-wrap:wrap}
.vote button{font:inherit;font-size:.95rem;line-height:1;padding:5px 9px;border-radius:99px;cursor:pointer;
border:1px solid var(--line);background:var(--card);color:var(--ink)}
.vote button.on{border-color:var(--accent);background:var(--soft)}
.mylink{margin-top:18px;font-size:.82rem;color:var(--muted)}
.vote .others{font-size:.78rem;color:var(--muted)}.voter{font-size:.8rem;color:var(--muted);margin-bottom:10px}
.muted{color:var(--muted)}.tags span{display:inline-block;font-size:.75rem;background:var(--soft);
color:var(--accent);border-radius:99px;padding:1px 8px;margin:0 4px 4px 0}
"""


def _lang() -> dict:
    return STRINGS.get(os.environ.get("PAGE_LANG", "en").lower(), STRINGS["en"])


def _e(value) -> str:
    return html.escape(str(value or ""))


def _long_date(day: date, s: dict) -> str:
    return f"{day.day} {s['months'][day.month - 1]}"


def _page(title: str, body: str, status: int = 200) -> HTMLResponse:
    doc = (
        f'<!doctype html><html lang="{_e(os.environ.get("PAGE_LANG", "en"))}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<meta name="robots" content="noindex">'
        f'<meta name="apple-mobile-web-app-title" content="{_e(_lang()["title"])}">'
        '<meta name="theme-color" content="#c4572a">'
        '<link rel="icon" type="image/png" href="/favicon.png">'
        '<link rel="apple-touch-icon" href="/apple-touch-icon.png">'
        f"<title>{_e(title)}</title><style>{CSS}</style></head><body><main>{body}</main></body></html>"
    )
    return HTMLResponse(doc, status_code=status, headers=HEADERS)


def _dish(meal: dict) -> str:
    return meal.get("recipe") or meal.get("title") or ""


def _safe_back(value) -> str:
    """Where to go after a vote: a path on this site only (never another host)."""
    value = str(value or "")
    if value.startswith("/") and not value.startswith("//") and "\\" not in value and len(value) <= 200:
        return value
    return "/"


def _parse_day(value: str | None) -> date | None:
    """A date from a query parameter; None if missing, invalid or out of a sensible range."""
    try:
        day = date.fromisoformat(value) if value else None
    except ValueError:
        return None
    return day if day and 2000 <= day.year <= 2100 else None


class Web:
    def __init__(self, db: MenuDB, public_url: str = ""):
        self.db = db
        self.public_host = urlsplit(public_url).netloc
        self.icons = {name: (STATIC / name).read_bytes() for name in ICONS}
        self.secure_cookie = public_url.startswith("https://")

    def _voter(self, request: Request) -> str | None:
        return self.db.voter_for_key(request.cookies.get(COOKIE))

    def _vote_form(self, recipe_id: int, voter: str, back: str, s: dict) -> str:
        votes = self.db.votes(recipe_id)
        mine = votes.get(voter)
        buttons = []
        for value, label, sign in (("like", s["like"], 1), ("dislike", s["dislike"], -1)):
            on = mine == sign  # pressing an active button clears the vote
            cls = ' class="on"' if on else ""
            buttons.append(
                f'<button name="vote" value="{"clear" if on else value}" title="{_e(label)}"{cls}>'
                f"{VOTE_ICONS[sign]}</button>"
            )
        others = " · ".join(f"{_e(name)} {VOTE_ICONS[v]}" for name, v in votes.items() if name != voter)
        others_html = f'<span class="others">{others}</span>' if others else ""
        return (
            f'<form class="vote" method="post" action="/vote"><input type="hidden" name="recipe" '
            f'value="{recipe_id}"><input type="hidden" name="back" value="{_e(back)}">{"".join(buttons)}'
            f"{others_html}</form>"
        )

    def _meal_json(self, meal: dict | None) -> dict | None:
        if not meal:
            return None
        return {
            "date": meal["date"], "slot": meal["slot"], "dish": _dish(meal), "covers": meal["covers"],
            "notes": meal["notes"], "recipe_id": meal["recipe_id"], "time": meal.get("time"),
        }

    async def week_page(self, request: Request) -> Response:
        return self._week(request)

    def _week(self, request: Request, key: str | None = None) -> Response:
        """The week page; with `key` (personal link), for that voter and with links that keep the key."""
        s = _lang()
        today = now().date()
        start = week_start(_parse_day(request.query_params.get("week")) or today)
        plan = self.db.plan(start, 7)
        status = plan["weeks"].get(start.isoformat())
        upcoming = self.db.next_meal(now())
        if key is None:
            key = request.cookies.get(COOKIE)
            base = "/"
        else:
            base = f"/vote/{key}"
        voter = self.db.voter_for_key(key)
        back = f"{base}?week={start}" if request.query_params.get("week") else base

        parts = ['<div class="top"><h1>', _e(s["week"].format(d=_long_date(start, s)))]
        if status:
            parts.append(f'<span class="badge">{_e(s["status"][status])}</span>')
        prev, nxt = start - timedelta(days=7), start + timedelta(days=7)
        parts.append(
            f'</h1><nav class="nav"><a href="{_e(base)}?week={prev}">{s["prev"]}</a>'
            f'<a href="{_e(base)}">{s["this_week"]}</a><a href="{_e(base)}?week={nxt}">{s["next"]}</a></nav></div>'
        )
        if voter:
            parts.append(f'<div class="voter">{_e(s["voting_as"].format(n=voter))}</div>')
        if status == "draft":
            parts.append(f'<div class="draft">{_e(s["draft_banner"])}</div>')
        if upcoming and start <= date.fromisoformat(upcoming["date"]) < start + timedelta(days=7):
            day = date.fromisoformat(upcoming["date"])
            when = s["today"] if day == today else s["days"][day.weekday()]
            dish = _e(_dish(upcoming))
            if upcoming["recipe_id"]:
                dish = f'<a href="/recipe/{upcoming["recipe_id"]}">{dish}</a>'
            label = [s["next_meal"], _e(when), s[upcoming["slot"]].lower()]
            if upcoming["covers"]:
                label.append(s["covers"].format(n=upcoming["covers"]))
            parts.append(f'<div class="hero"><small>{" · ".join(label)}</small><div class="dish">{dish}</div></div>')
        parts.append('<div class="days">')
        for entry in plan["days"]:
            day = date.fromisoformat(entry["date"])
            meals = {m["slot"]: m for m in entry["meals"]}
            cls = "day today" if day == today else "day"
            parts.append(
                f'<section class="{cls}"><div class="name">{s["days"][day.weekday()]}'
                f"<small>{_e(_long_date(day, s))}</small></div>"
            )
            for slot in ("lunch", "dinner"):
                meal = meals.get(slot)
                if not meal:
                    parts.append(f'<div class="meal empty"><small>{s[slot]}</small><div class="dish">—</div></div>')
                    continue
                is_next = upcoming and upcoming["date"] == entry["date"] and upcoming["slot"] == slot
                dish = _e(_dish(meal))
                if meal["recipe_id"]:
                    dish = f'<a href="/recipe/{meal["recipe_id"]}">{dish}</a>'
                meta = " · ".join(
                    ([s["covers"].format(n=meal["covers"])] if meal["covers"] else [])
                    + ([_e(meal["notes"])] if meal["notes"] else [])
                )
                vote = self._vote_form(meal["recipe_id"], voter, back, s) if voter and meal["recipe_id"] else ""
                parts.append(
                    f'<div class="meal{" next" if is_next else ""}"><small>{s[slot]}</small>'
                    f'<div class="dish">{dish}</div><div class="meta">{meta}</div>{vote}</div>'
                )
            parts.append("</section>")
        parts.append("</div>")
        if voter:  # only ever shown to the voter whose key this is
            parts.append(
                f'<p class="mylink"><a href="/vote/{_e(key)}">{s["my_link"]}</a> · {_e(s["my_link_hint"])}</p>'
            )
        return _page(s["title"], "".join(parts))

    async def recipe_page(self, request: Request) -> Response:
        s = _lang()
        try:
            recipe = self.db.find_recipe(int(request.path_params["id"]))
        except (ValueError, KeyError, OverflowError):
            return _page(s["not_found"], f'<p><a href="/">{s["back"]}</a></p><h1>{s["not_found"]}</h1>', 404)
        meta = [s["servings"].format(n=recipe["servings"])]
        if recipe["prep_minutes"]:
            meta.append(s["minutes"].format(n=recipe["prep_minutes"]))
        items = []
        for ing in recipe["ingredients"]:
            qty = ing.get("quantity")
            amount = f"{qty:g} {ing.get('unit') or ''}".strip() if qty is not None else ""
            items.append(f"<li>{_e(amount + ' ' if amount else '')}{_e(ing['name'])}</li>")
        steps = [f"<li>{_e(line.strip())}</li>" for line in recipe["steps"].splitlines() if line.strip()]
        body = [
            f'<p class="nav"><a href="/">{s["back"]}</a></p><article class="recipe">',
            f'<h1>{_e(recipe["name"])}</h1><p class="muted">{" · ".join(meta)}</p>',
        ]
        voter = self._voter(request)
        if voter:
            body.append(self._vote_form(recipe["id"], voter, f"/recipe/{recipe['id']}", s))
        if recipe["tags"]:
            body.append('<p class="tags">' + "".join(f"<span>{_e(t)}</span>" for t in recipe["tags"]) + "</p>")
        body.append(f'<h2>{s["ingredients"]}</h2><ul>{"".join(items)}</ul>')
        if steps:
            body.append(f'<h2>{s["steps"]}</h2><ol>{"".join(steps)}</ol>')
        if recipe["notes"]:
            body.append(f'<p class="muted">{_e(recipe["notes"])}</p>')
        if recipe["source_url"]:
            body.append(
                f'<p class="muted">{s["source"]} : <a href="{_e(recipe["source_url"])}" rel="noopener noreferrer">'
                f'{_e(recipe["source_url"])}</a></p>'
            )
        body.append("</article>")
        return _page(recipe["name"], "".join(body))

    async def api_next(self, request: Request) -> Response:
        return JSONResponse(self._meal_json(self.db.next_meal(now())) or {}, headers={"Cache-Control": "no-cache"})

    async def api_today(self, request: Request) -> Response:
        today = now().date()
        meals = [self._meal_json(m) for m in self.db.meals(today, 1)]
        return JSONResponse({"date": today.isoformat(), "weekday": DAYS[today.weekday()], "meals": meals},
                            headers={"Cache-Control": "no-cache"})

    async def api_week(self, request: Request) -> Response:
        start = week_start(_parse_day(request.query_params.get("start")) or now().date())
        meals = [self._meal_json(m) for m in self.db.meals(start, 7)]
        return JSONResponse({"start": start.isoformat(), "status": self.db.week_status(start), "meals": meals},
                            headers={"Cache-Control": "no-cache"})

    async def vote_link(self, request: Request) -> Response:
        """Personal link: the plan with this voter's buttons (bookmarkable). It also (re)sets the cookie so the
        plain page recognises the voter in this browser."""
        key = request.path_params["key"]
        if not self.db.voter_for_key(key):
            s = _lang()
            return _page(s["title"], f'<p><a href="/">{s["back"]}</a></p><h1>{_e(s["bad_link"])}</h1>', 404)
        response = self._week(request, key)
        response.headers["Cache-Control"] = "no-store"
        response.set_cookie(COOKIE, key, max_age=COOKIE_MAX_AGE, path="/", httponly=True,
                            secure=self.secure_cookie, samesite="lax")
        return response

    async def vote(self, request: Request) -> Response:
        voter = self._voter(request)
        if not voter:
            return Response("Forbidden", status_code=403)
        # SameSite=Lax already keeps the cookie off cross-site POSTs; also refuse a foreign Origin.
        # Behind a reverse proxy the Host header is the backend's, so compare with the public URL too.
        origin = request.headers.get("origin")
        if origin and urlsplit(origin).netloc not in {self.public_host, request.headers.get("host")}:
            return Response("Forbidden", status_code=403)
        form = await request.form()
        try:
            self.db.vote(int(str(form.get("recipe", ""))), voter, str(form.get("vote", "")))
        except (ValueError, OverflowError):
            return Response("Bad request", status_code=400)
        return RedirectResponse(_safe_back(form.get("back")), status_code=303)

    async def icon(self, request: Request) -> Response:
        name = request.url.path.lstrip("/")
        if name == "favicon.ico":
            name = "favicon.png"
        return Response(self.icons[name], media_type="image/png",
                        headers={"Cache-Control": "public, max-age=86400", "X-Content-Type-Options": "nosniff"})

    def mount(self, mcp) -> None:
        """Add the public routes to an MCPServer (no OAuth on these)."""
        for name in (*ICONS, "favicon.ico"):
            mcp.custom_route(f"/{name}", methods=["GET"])(self.icon)
        mcp.custom_route("/vote/{key}", methods=["GET"])(self.vote_link)
        mcp.custom_route("/vote", methods=["POST"])(self.vote)
        mcp.custom_route("/", methods=["GET"])(self.week_page)
        mcp.custom_route("/recipe/{id:int}", methods=["GET"])(self.recipe_page)
        mcp.custom_route("/api/next", methods=["GET"])(self.api_next)
        mcp.custom_route("/api/today", methods=["GET"])(self.api_today)
        mcp.custom_route("/api/week", methods=["GET"])(self.api_week)
