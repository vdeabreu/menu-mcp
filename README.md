# menu-mcp

An MCP server to plan the household's meals with Claude: a recipe book, a weekly
meal plan with a number of covers per meal, planning preferences, and a shopping
list computed from the plan. The plan is also published on a read-only web page
and a small JSON API, for a dashboard or a phone widget.

It pairs well with a shopping-list MCP server such as
[bring-mcp](https://github.com/vdeabreu/bring-mcp): `shopping_list` returns items
ready to be added there.

## How it's meant to be used

1. Set your preferences once: which meals to plan each weekday, the default
   number of covers (weekday lunch, weekday dinner, weekend lunch, weekend dinner),
   meal times, free-text notes.
2. Each week, ask Claude to plan next week (prompt `plan_week`). It reads the
   preferences and the recipe book, can adjust covers from your calendar, proposes
   a plan and waits for your approval.
3. Once approved, the plan is saved and marked *validated*, the ingredients are
   scaled to each meal's covers, merged, and added to your shopping list. The week
   is then marked *shopped*.
4. The web page shows the week and the next meal; `/api/next` feeds a widget.

The recipe book starts empty and grows as you plan: Claude saves the recipes you
agree on.

## Tools

| Tool | What it does |
| --- | --- |
| `get_preferences` / `set_preferences` | Meals to plan per weekday, default covers, meal times, notes |
| `list_recipes` | Recipes with tags, last time served and how often |
| `get_recipe` / `save_recipe` / `delete_recipe` | The recipe book (quantities for `servings`) |
| `get_plan` | Planned meals per day, meals still to plan, week status |
| `set_meals` / `clear_meals` | Plan meals: a recipe or a free title ("Leftovers"), covers, notes |
| `set_week_status` | `draft` → `validated` → `shopped` |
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

## Configuration

| Variable | Default | |
| --- | --- | --- |
| `TIMEZONE` | `UTC` | IANA time zone for "today" and the next meal |
| `PAGE_LANG` | `en` | Web page language: `en` or `fr` |
| `DATA_DIR` | `~/.menu-mcp` | Where the SQLite file lives |
| `MCP_PASSWORD` | | Remote only: OAuth password page, 20+ characters |
| `PUBLIC_URL` | | Remote only: public https base URL |
| `PORT` | `8768` | Remote only |
| `LISTEN_HOST` | `127.0.0.1` | Remote only |
| `ALLOWED_REDIRECT_URIS` | claude.ai callbacks | Remote only |

## Running

Local (Claude Desktop, stdio):

```json
{ "mcpServers": { "menu": { "command": "menu-mcp", "env": { "TIMEZONE": "Europe/Paris" } } } }
```

Remote (claude.ai connector): same setup as bring-mcp, see
[docs/deploy.md](https://github.com/vdeabreu/menu-mcp/blob/main/docs/deploy.md).
Unlike `/mcp`, the reverse proxy must leave `/`, `/recipe/` and `/api/` open.

## Security

- `/mcp` needs an OAuth token obtained through a password page; after 5 wrong
  passwords in 15 minutes, login is locked for 15 minutes.
- The web page and API are public by design and read-only. They send a strict
  Content-Security-Policy (no scripts) and `noindex`.
- Every tool call is logged with its arguments.
- The data directory is 0700 and the SQLite file 0600 (it holds OAuth tokens).

## Development

```bash
pip install -e ".[dev]"
pytest
ruff check .
```

MIT licence.
