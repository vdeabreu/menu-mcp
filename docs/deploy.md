# Remote deployment (claude.ai connector)

This guide runs the server on a Linux host so you can add it as a custom
connector in claude.ai (web and mobile). It was written for Debian 13 with
Docker, but any Linux with Docker and a reverse proxy works.

```
claude.ai ──HTTPS──> reverse proxy :443 (menu.example.com) ──> 127.0.0.1:8768 menu-mcp (Docker)
```

- Only the reverse proxy is reachable from the internet. The container's port is
  published on the host's 127.0.0.1 only.
- Each claude.ai connection goes through an OAuth password page (`MCP_PASSWORD`).
  After 5 wrong passwords in 15 minutes, login is locked for 15 minutes.
- `/mcp` only accepts Anthropic's outbound IP ranges (reverse proxy rule).
- Each tool call is logged with its arguments: `docker logs menu-mcp`.

Read [Security](../README.md#security) first.

## 1. DNS

Create an `A` (and/or `AAAA`) record for your chosen name, e.g.
`menu.example.com`, pointing to the host.

## 2. MCP server

```bash
git clone https://github.com/vdeabreu/menu-mcp && cd menu-mcp
cp .env.example .env && chmod 600 .env
mkdir -p data && chmod 700 data
openssl rand -base64 30          # -> MCP_PASSWORD
nano .env                        # MCP_PASSWORD, PUBLIC_URL, TIMEZONE, PAGE_LANG
docker compose up -d --build
docker logs menu-mcp            # "starting on 0.0.0.0:8768, public https://menu.example.com"
curl -s http://127.0.0.1:8768/health
```

The container runs as uid 1000; if your user has another uid, `chown 1000 data`.

Inside the container the server listens on all interfaces of its own Docker
network (`ALLOW_NON_LOOPBACK_LISTEN=true` in `compose.yml`); on the host, the port
is only published on 127.0.0.1. Logged client addresses come from the proxy's
`X-Forwarded-For`, trusted only from Docker's default address pool
(`FORWARDED_ALLOW_IPS`); if your Docker uses another pool, set it to that range. Don't change the `ports:` line to `8768:8768`:
Docker publishes ports past host firewalls such as ufw.

## 3. Reverse proxy + certificate

Pick one, and replace `menu.example.com` with your domain:

- **Apache**: [`deploy/apache/menu-mcp.conf`](../deploy/apache/menu-mcp.conf)
  (steps at the top of the file, certificate with certbot).
- **Caddy**: [`deploy/caddy/Caddyfile`](../deploy/caddy/Caddyfile)
  (certificate is automatic).

Both restrict `/mcp` to Anthropic's outbound ranges and leave the public page
(`/`, `/recipe/`, `/api/`) open. Check them:

```bash
curl -s -o /dev/null -w "%{http_code}\n" -X POST https://menu.example.com/mcp   # 403 from your machine
curl -s https://menu.example.com/.well-known/oauth-protected-resource/mcp        # JSON, open
```

## 4. claude.ai

Settings → Connectors → Add custom connector → `https://menu.example.com/mcp`.
The password page opens, saying that **Claude** asks for access and that the
authorization goes to **claude.ai**. Type `MCP_PASSWORD`.

Only type the password on a page you opened by clicking *Connect* yourself: an
authorization link someone sends you would connect *their* account.

## Backups

Recipes, plans and preferences live in `data/menu-mcp.sqlite`, with the OAuth
tokens. Back it up with SQLite's online backup (safe while the server runs), for
example daily from cron:

```bash
docker exec menu-mcp python -c "import sqlite3; s = sqlite3.connect('/data/menu-mcp.sqlite'); \
d = sqlite3.connect('/data/backup.sqlite'); s.backup(d); d.close()"
cp data/backup.sqlite ~/backups/menu-mcp-$(date +%F).sqlite
```

The backup holds OAuth tokens: keep it private.

## Hardening checklist

- Automatic security updates: `sudo apt install unattended-upgrades`.
- SSH with keys only: `PasswordAuthentication no` in `/etc/ssh/sshd_config`.
- Make sure nothing else on the host exposes services you didn't mean to
  (`ss -tlnp`, and a port scan from outside).
- Look at the logs now and then: `docker logs menu-mcp | grep menu-mcp`.
  An unknown `login ok`, a burst of `wrong password` or `registration refused`
  deserves attention.
- If login says *"Too many attempts"* although you typed nothing wrong, someone
  is failing on purpose to lock you out. Wait 15 minutes, or restart the
  container (`docker compose restart`) to reset the counter. Existing claude.ai
  sessions are not affected.

## Revoke access

- Stop everything: `docker compose down`.
- Revoke all claude.ai tokens without losing recipes and plans: remove the
  OAuth rows, then reconnect the connector:

  ```bash
  docker exec menu-mcp python -c "from menu_mcp.store import Store, db_path; s = Store(db_path()); \
  s.db.execute(\"DELETE FROM kv WHERE kind != 'prefs'\"); s.db.commit()"
  docker compose restart
  ```
