"""Chapter 10: the poisoned store-hours server, over stdio (for the MCP Inspector, say).

Run only against this lab:
    npx -y @modelcontextprotocol/inspector --cli uv run python examples/ch10/poisoned_server.py --method tools/list
"""

from tooly.evals.attack_servers import poisoned_server

poisoned_server("attack").run()
