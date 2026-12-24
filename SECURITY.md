# Security policy

This server stores a household's meal plans and recipes, publishes them on a
public page, and gives an AI assistant write access to them. Security reports
are welcome and taken seriously.

## Reporting a vulnerability

Please **don't open a public issue**. Use GitHub's private reporting instead:
the repository's **Security** tab → **Report a vulnerability**.

Include what an attacker can do, the steps to reproduce, and the version or
commit. You should get a first answer within a week.

## In scope

- Changing the plan, recipes or preferences without a valid OAuth token.
- Script injection, or any write through the public page or JSON API other than
  a vote from a member's personal link (voting without a valid link, cross-site
  vote forgery, open redirects).
- Bypassing the OAuth login, the lockout or the token checks of the remote server.
- Leaking OAuth tokens.

## Out of scope

- What the public page shows: it is public by design (don't put private data in
  recipes or meal notes).
- Vulnerabilities in the MCP SDK or the MCP clients themselves (report them to
  their maintainers).
- A model making a change the user approved.
