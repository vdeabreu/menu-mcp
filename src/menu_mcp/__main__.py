"""Local menu MCP server over stdio, for Claude Desktop and other local MCP clients."""

from mcp.server.mcpserver import MCPServer

from . import tools
from .db import MenuDB
from .store import Store, db_path


def build() -> MCPServer:
    mcp = MCPServer("menu", title="Meal planner", instructions=tools.INSTRUCTIONS)
    tools.register(mcp, MenuDB(Store(db_path()).db))
    return mcp


def main() -> None:
    build().run("stdio")


if __name__ == "__main__":
    main()
