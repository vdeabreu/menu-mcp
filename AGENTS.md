# AGENTS.md

Notes for coding agents (and humans) working on this repository. The README covers
what the project does and how to set it up; this file covers what to keep in mind
when changing it.

## Layout

- `src/menu_mcp/db.py`: the data model (recipes, meals, weeks, preferences), the
  shopping-list aggregation and `next_meal`. Tables live in the same SQLite file
  as the OAuth store; preferences are a `kv` row (`kind = 'prefs'`).
- `src/menu_mcp/tools.py`: every tool and prompt, plus `INSTRUCTIONS`.
  `register()` is the only place tools are defined.
- `src/menu_mcp/web.py`: the public page, the JSON API and the vote routes,
  mounted as custom routes of the MCP server (no OAuth on them).
- `src/menu_mcp/voters.py`: CLI to add / list / remove voters (personal links).
- `deploy/backup.sh`: daily database backup for cron.
- `src/menu_mcp/server.py`: remote HTTP server (OAuth, audit log, web routes).
  `src/menu_mcp/__main__.py`: local stdio server.
- `src/menu_mcp/auth.py`, `store.py`: copied from bring-mcp (itself from
  proton-mcp). A security fix in one probably applies to the others.

## Commands

```bash
pip install -e ".[dev]"
pytest
ruff check .
docker build -t menu-mcp .
```

`server.py` reads its configuration at import time, so `tests/test_server.py`
imports it in a subprocess.

## Releasing

Same process as bring-mcp: bump `version` in `pyproject.toml`, commit, push a tag
`vX.Y.Z`. `.github/workflows/release.yml` checks the tag, runs the tests,
publishes to PyPI (trusted publishing, environment `pypi`, to be set up on
pypi.org first), then `server.json` to the MCP Registry as
`io.github.vdeabreu/menu-mcp`. Keep the `mcp-name:` comment at the top of the
README. Never move or reuse a tag. A new environment variable goes in the README
configuration table, `.env.example` and `server.json`.

## Invariants: don't break these

- **Bounded inputs.** Names, lines and texts go through the `Name` / `Line` /
  `Text` types in `tools.py` (length limits, no control characters).
- **The web side is public and read-only for visitors.** The one write route is
  `POST /vote`, and it needs a voter cookie set by a personal link (`voters.py`,
  keys stored hashed). Keep its checks: `SameSite=Lax` `HttpOnly` cookie, foreign
  `Origin` refused, `_safe_back()` for the redirect. No script on the page
  (strict CSP), everything escaped with `html.escape`. Recipe names, notes,
  voter names and source URLs are user content.
- **One dislike sets a recipe aside** (`db.rating`): `set_meal` refuses a disliked
  recipe, and the instructions tell the model not to propose it.
- **`set_meals` is all or nothing.** The tool wrapper rolls back on error; only
  commit after the whole batch succeeded.
- **The server never talks to the shopping-list app.** `shopping_list` returns
  items; the model adds them with the other connector after the user validated
  the plan. Keep it decoupled.
- **Validation hands over the shopping list.** `set_week_status validated`
  returns it so the validating client adds it at once; a shopped week can't be
  validated again (no double shopping). Keep that guard.
- **Bad query parameters never break the page.** Out-of-range dates fall back to
  this week, unknown or huge recipe ids are a 404.
- **Errors are readable, internals aren't.** `ValueError` becomes a `ToolError`
  with its message; anything else is logged and reported generically.
- **Private data directory** (0700) and SQLite file (0600): it holds OAuth tokens.
- **Remote hardening** as in bring-mcp: loopback listen unless
  `ALLOW_NON_LOOPBACK_LISTEN=true`, 20+ character `MCP_PASSWORD`, claude.ai
  redirect URIs only, `FORWARDED_ALLOW_IPS` never `"*"`.

## Conventions

- Python 3.12+, ruff with line length 120. Code, docs and tool descriptions in
  English; web page strings in `web.STRINGS` (en, fr).
- Weeks start on Monday. Dates are ISO strings in the database; "today" comes
  from `db.now()` (`TIMEZONE`).
- Add a test with each change.
- Keep the repo generic: no personal domains, IPs, host names or household data
  (use `menu.example.com`).
