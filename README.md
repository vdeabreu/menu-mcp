# menu-mcp

[![CI](https://github.com/vdeabreu/menu-mcp/actions/workflows/ci.yml/badge.svg)](https://github.com/vdeabreu/menu-mcp/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)](https://github.com/vdeabreu/menu-mcp/blob/main/LICENSE)

<!-- mcp-name: io.github.vdeabreu/menu-mcp -->

An [MCP](https://modelcontextprotocol.io) server to plan a household's meals with
Claude (or any MCP client): a recipe book, a weekly meal plan with a number of
covers per meal, planning preferences, and a shopping list scaled from the plan.
The plan is also published on a read-only web page and a small JSON API, for a
dashboard or a phone widget.

It pairs well with a shopping-list server such as
[bring-mcp](https://github.com/vdeabreu/bring-mcp): validating a week returns
items ready to be added there.

## How it's meant to be used

1. Set the preferences once: which meals to plan each weekday, the default
   number of covers (weekday lunch, weekday dinner, weekend lunch, weekend
   dinner), meal times, and free-text notes for the planner.
2. Each week, ask Claude to plan next week (prompt `plan_week`). It reads the
   preferences and the recipe book, can adjust covers from your calendar, and
   saves its proposal as a **draft**, which the page shows with a banner.
3. Anyone in the household who has the connector can adjust the draft. When one
   of you approves, the week is **validated**: the response holds the
   ingredients, scaled to each meal's covers and merged, and Claude adds them to
   your shopping list right away, then marks the week **shopped**.
4. The web page shows the week and the next meal; `/api/next` feeds a widget.
5. Each member of the household rates recipes with 👍 / 👎, on the page through
   their personal link or by telling Claude. One 👎 is enough: the recipe is set
   aside and can't be planned again until that vote is cleared. Liked recipes are
   favoured; new ones stay "untested" until someone rates them.

The recipe book starts empty and grows as you plan: Claude saves the recipes you
agree on.

## Tools

| Tool | What it does |
| --- | --- |
| `get_preferences` / `set_preferences` | Meals to plan per weekday, default covers, meal times, notes |
| `list_recipes` | Recipes with tags, last time served and how often |
| `get_recipe` / `save_recipe` / `delete_recipe` | The recipe book (quantities for `servings`) |
| `vote_recipe` | A member likes or dislikes a recipe, or clears their vote |
| `get_plan` | Planned meals per day, meals still to plan, week status |
| `set_meals` / `clear_meals` | Plan meals: a recipe or a free title ("Leftovers"), covers, notes |
| `set_week_status` | `draft` → `validated` (returns the shopping list) → `shopped` |
| `shopping_list` | Ingredients of the planned meals, scaled and merged, as name + spec |

Prompt: `plan_week(start, notes)`.

## Web page and API

Public and read-only (no OAuth): don't put anything private in recipes or notes.

| Path | Content |
| --- | --- |
| `/` | The current week (`?week=YYYY-MM-DD` for another), next meal highlighted |
| `/recipe/{id}` | A recipe |
| `/api/next` | The meal being served or coming next (`{}` if none) |
| `/api/today` | Today's meals |
| `/api/week?start=YYYY-MM-DD` | A week's meals and status |

A meal stays "next" until two hours after its time (`meal_times` preference).

### Votes on the page

The page stays the same for everyone. Each member of the household gets a
personal link that turns on 👍 / 👎 buttons for them, on that browser:

```bash
docker exec menu-mcp python -m menu_mcp.voters add Alice   # prints Alice's link, once
docker exec menu-mcp python -m menu_mcp.voters list
docker exec menu-mcp python -m menu_mcp.voters remove Alice  # removes Alice and her votes
```

The link shows the plan with that member's buttons and can be bookmarked or
added to the home screen. It also stores the key in a cookie (`HttpOnly`,
`Secure`, `SameSite=Lax`), so the plain page recognises them in that browser; a
"My voting link" footer, shown only to them, gives the link back. `add` on an existing name issues a new
link and the old one stops working. Keys are stored hashed.

Home Assistant example (REST sensor):

```yaml
sensor:
  - platform: rest
    name: Next meal
    resource: https://menu.example.com/api/next
    value_template: "{{ value_json.dish | default('—') }}"
    json_attributes: [date, slot, time, covers, notes]
    scan_interval: 900
```

## Local setup (Claude Desktop)

Requirements: [uv](https://docs.astral.sh/uv/) (or Python 3.12+).

Add the server to `claude_desktop_config.json` (Claude Desktop → Settings →
Developer → Edit Config):

```json
{
  "mcpServers": {
    "menu": {
      "command": "uvx",
      "args": ["menu-mcp"],
      "env": { "TIMEZONE": "Europe/Paris" }
    }
  }
}
```

Fully quit and restart Claude Desktop after editing the file. Without uv:
`pip install menu-mcp`, then use `"command": "menu-mcp"` and no `args`. The local
server has the tools only; the web page comes with the remote server.

### Configuration

| Variable | Default | |
| --- | --- | --- |
| `TIMEZONE` | `UTC` | IANA time zone for "today" and the next meal |
| `DATA_DIR` | `~/.menu-mcp` | Where the SQLite file (recipes, plan, preferences, OAuth tokens) is kept |
| `PAGE_LANG` | `en` | Remote only: web page language, `en` or `fr` |
| `MCP_PASSWORD` | | Remote only: OAuth password page, 20+ characters |
| `PUBLIC_URL` | | Remote only: public https base URL |
| `PORT` | `8768` | Remote only |
| `LISTEN_HOST` | `127.0.0.1` | Remote only |
| `ALLOWED_REDIRECT_URIS` | claude.ai callbacks | Remote only |

## Remote setup (claude.ai connector)

`python -m menu_mcp.server` (or `menu-mcp-remote`) serves the same tools over
streamable HTTP, behind a single-user OAuth password page, for claude.ai on the
web and mobile, plus the public page and API. A Dockerfile and compose file are
included, plus Apache and Caddy configs that only let Anthropic's IP ranges reach
`/mcp` and leave the page open.

Several people can connect their own claude.ai account with the same password:
they all work on the same plan.

See **[docs/deploy.md](https://github.com/vdeabreu/menu-mcp/blob/main/docs/deploy.md)**
for the full guide (Docker, reverse proxy, claude.ai, voters, backups).

## Security

- **What's at stake.** The server holds your recipes, meal plans and
  preferences; connected clients can change them. The page shows the plan, the
  recipes and the meal notes to anyone who has the URL (`noindex`, but not
  secret).
- **The public side is read-only for visitors.** The only write is a vote, and it
  needs a member's personal link (a 192-bit key, stored hashed, kept in an
  `HttpOnly` `SameSite=Lax` cookie; a foreign `Origin` is refused). No script on
  the page (strict Content-Security-Policy), every value escaped, and a vote can
  only redirect to a page of the site.
- **Inputs are bounded.** Names, notes and recipe texts are length-limited and
  free of control characters; `delete_recipe` and `clear_meals` carry the MCP
  `destructiveHint`, so clients can ask before running them.
- **Remote mode**: the same hardening as bring-mcp and proton-mcp. OAuth with a
  20+ character password, a lockout after 5 failures, claude.ai callbacks only,
  a capped number of clients, a password page that can't be framed, `/mcp`
  restricted to Anthropic's outbound IPs by the reverse proxy, a refusal to
  listen on a public address, every tool call logged, a read-only and
  unprivileged container.
- **Remote mode, known limits:** the lockout is global, and anyone can add your
  server URL to *their own* claude.ai account and send you the resulting
  authorization link: only type the password right after clicking *Connect*
  yourself.

To report a vulnerability, see
[SECURITY.md](https://github.com/vdeabreu/menu-mcp/blob/main/SECURITY.md).

## Limitations

- Ingredient merging ignores case, accents and a final `s`/`x`; it doesn't know
  other plurals or synonyms. Units aren't converted: quantities in the same unit
  are summed, 200 g and 1 kg of the same ingredient are listed side by side
  ("200 g + 1 kg").
- Weeks start on Monday; meals are lunch and dinner only.
- One household per server: everyone who connects shares the same data.

## Development

```bash
git clone https://github.com/vdeabreu/menu-mcp && cd menu-mcp
pip install -e ".[dev]"
pytest
ruff check .
```

Tests use a temporary database: tools (preferences, recipes, all-or-nothing
plans, scaled and merged shopping list, week statuses, votes), the public page
(escaping, headers, edge-case parameters, voter links, vote CSRF and redirect
checks), the OAuth flow and the startup checks.

## License

MIT.
