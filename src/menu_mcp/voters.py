"""Manage the household members who can vote on the public page.

    python -m menu_mcp.voters add NAME      # prints NAME's personal link (shown once)
    python -m menu_mcp.voters remove NAME   # removes NAME and their votes
    python -m menu_mcp.voters list

`add` on an existing name gives it a new link; the old one stops working.
"""

import os
import sys

from .db import MenuDB
from .store import Store, db_path


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    db = MenuDB(Store(db_path()).db)
    if args[:1] == ["list"] and len(args) == 1:
        print("\n".join(db.voters()) or "(no voters)")
        return 0
    if len(args) == 2 and args[0] == "add":
        key = db.add_voter(args[1])
        base = (os.environ.get("PUBLIC_URL") or "https://menu.example.com").rstrip("/")
        print(f"Personal voting link for {args[1].strip()} (keep it private, it's shown only once):")
        print(f"{base}/vote/{key}")
        return 0
    if len(args) == 2 and args[0] == "remove":
        if db.remove_voter(args[1]):
            print(f"Removed {args[1]} and their votes.")
            return 0
        print(f"No voter named {args[1]}.", file=sys.stderr)
        return 1
    print(__doc__, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
