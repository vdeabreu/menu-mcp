"""Recipe votes: data model, tool, voter links and the page's vote buttons."""

import asyncio
import json
from datetime import date

import pytest
from mcp.server.mcpserver import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from starlette.applications import Starlette
from starlette.routing import Route
from starlette.testclient import TestClient

from menu_mcp import tools, voters, web
from menu_mcp.db import MenuDB, rating
from menu_mcp.store import Store

PUBLIC = "https://menu.example.com"


@pytest.fixture
def db(tmp_path):
    db = MenuDB(Store(tmp_path / "db.sqlite").db)
    db.save_recipe({"name": "Hachis", "servings": 4, "ingredients": [{"name": "Boeuf", "quantity": 500, "unit": "g"}]})
    db.set_meal(date(2027, 1, 4), "dinner", 1, "", 2, "")
    db.commit()
    return db


@pytest.fixture
def site(db, monkeypatch):
    monkeypatch.setattr(web, "now", lambda: __import__("datetime").datetime(2027, 1, 4, 10, 0))
    monkeypatch.setenv("PAGE_LANG", "fr")
    w = web.Web(db, PUBLIC)
    w.secure_cookie = False  # the test client speaks plain http
    app = Starlette(routes=[
        Route("/", w.week_page), Route("/recipe/{id:int}", w.recipe_page),
        Route("/vote/{key}", w.vote_link), Route("/vote", w.vote, methods=["POST"]),
    ])
    return TestClient(app, base_url="http://menu.example.com", follow_redirects=False)


def test_rating_one_dislike_is_enough():
    assert rating({}) == "untested"
    assert rating({"A": 1}) == "liked"
    assert rating({"A": 1, "B": -1}) == "disliked"


def test_votes_and_disliked_recipes_cannot_be_planned(db):
    db.add_voter("Alice")
    db.add_voter("Bob")
    assert db.vote("Hachis", "alice", "like")["rating"] == "liked"
    out = db.vote(1, "Bob", "dislike")
    assert out == {"recipe": "Hachis", "votes": {"Alice": 1, "Bob": -1}, "rating": "disliked"}
    with pytest.raises(ValueError, match="disliked by Bob"):
        db.set_meal(date(2027, 1, 5), "dinner", "Hachis", "", None, "")
    assert db.vote(1, "Bob", "clear")["rating"] == "liked"
    with pytest.raises(ValueError, match="Unknown voter 'Eve'. Voters: Alice, Bob"):
        db.vote(1, "Eve", "like")
    db.remove_voter("Alice")
    assert db.votes(1) == {}


def test_new_key_replaces_old_one(db):
    old = db.add_voter("Alice")
    new = db.add_voter("Alice")
    assert db.voter_for_key(old) is None and db.voter_for_key(new) == "Alice"
    assert db.voter_for_key("") is None and db.voter_for_key("x" * 500) is None


def test_vote_tool_and_list_recipes_rating(db):
    mcp = MCPServer("test")
    tools.register(mcp, db)

    def call(name, **args):
        result = asyncio.run(mcp.call_tool(name, args))
        if result.structured_content is not None:
            return result.structured_content.get("result", result.structured_content)
        return json.loads(result.content[0].text)

    db.add_voter("Alice")
    assert call("vote_recipe", recipe="Hachis", voter="Alice", vote="dislike")["rating"] == "disliked"
    assert call("list_recipes")[0]["rating"] == "disliked"
    with pytest.raises(ToolError, match="disliked by Alice"):
        call("set_meals", meals=[{"date": "2027-01-06", "slot": "dinner", "recipe": "Hachis"}])


def test_public_page_has_no_buttons(site):
    page = site.get("/").text
    assert "<form" not in page and "votez" not in page
    assert site.post("/vote", data={"recipe": "1", "vote": "like"}).status_code == 403


def test_voter_link_sets_cookie_and_voting_works(site, db):
    key = db.add_voter("Alice")
    assert site.get("/vote/wrong-key").status_code == 404
    r = site.get(f"/vote/{key}")
    assert r.status_code == 200 and "Vous votez en tant que Alice" in r.text
    assert "httponly" in r.headers["set-cookie"].lower() and "samesite=lax" in r.headers["set-cookie"].lower()
    assert r.headers["cache-control"] == "no-store"
    page = site.get("/").text
    assert "Vous votez en tant que Alice" in page and 'value="like"' in page
    r = site.post("/vote", data={"recipe": "1", "vote": "like", "back": "/?week=2027-01-04"})
    assert r.status_code == 303 and r.headers["location"] == "/?week=2027-01-04"
    assert db.votes(1) == {"Alice": 1}
    assert 'value="clear"' in site.get("/recipe/1").text  # the active button now clears the vote
    site.post("/vote", data={"recipe": "1", "vote": "clear"})
    assert db.votes(1) == {}


@pytest.mark.parametrize("back", ["https://evil.example/", "//evil.example/", "/\\evil", "x" * 300])
def test_vote_never_redirects_elsewhere(site, db, back):
    site.get(f"/vote/{db.add_voter('Alice')}")
    r = site.post("/vote", data={"recipe": "1", "vote": "like", "back": back})
    assert r.headers["location"] == "/"


def test_vote_refuses_foreign_origin_and_bad_input(site, db):
    site.get(f"/vote/{db.add_voter('Alice')}")
    assert site.post("/vote", data={"recipe": "1", "vote": "like"},
                     headers={"origin": "https://evil.example"}).status_code == 403
    assert site.post("/vote", data={"recipe": "1", "vote": "like"}, headers={"origin": PUBLIC}).status_code == 303
    assert site.post("/vote", data={"recipe": "99", "vote": "like"}).status_code == 400
    assert site.post("/vote", data={"recipe": "1", "vote": "love"}).status_code == 400
    assert site.post("/vote", data={"recipe": "9" * 30, "vote": "like"}).status_code == 400


def test_voters_cli(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    monkeypatch.setenv("PUBLIC_URL", PUBLIC)
    assert voters.main(["add", "Alice"]) == 0
    assert f"{PUBLIC}/vote/" in capsys.readouterr().out
    assert voters.main(["list"]) == 0 and "Alice" in capsys.readouterr().out
    assert voters.main(["remove", "Alice"]) == 0
    assert voters.main(["remove", "Alice"]) == 1
    assert voters.main([]) == 2


def test_page_lets_browsers_send_their_origin(site, db):
    """With Referrer-Policy no-referrer, browsers send "Origin: null" on the form and every vote failed."""
    assert site.get("/").headers["referrer-policy"] == "same-origin"
    site.get(f"/vote/{db.add_voter('Alice')}")
    assert site.post("/vote", data={"recipe": "1", "vote": "like"}, headers={"origin": "null"}).status_code == 403


def test_personal_link_is_bookmarkable_and_keeps_the_key(site, db):
    key = db.add_voter("Alice")
    page = site.get(f"/vote/{key}?week=2027-01-04").text
    assert f'href="/vote/{key}?week=2027-01-11"' in page  # week navigation keeps the personal link
    assert 'href="/recipe/1"' in page  # recipe links are absolute, not relative to /vote/
    assert f'name="back" value="/vote/{key}?week=2027-01-04"' in page
    assert f'<a href="/vote/{key}">Mon lien de vote</a>' in page


def test_my_link_only_for_the_voter(site, db):
    assert "Mon lien de vote" not in site.get("/").text
    key = db.add_voter("Alice")
    site.get(f"/vote/{key}")
    assert f'<a href="/vote/{key}">Mon lien de vote</a>' in site.get("/").text  # through the cookie
