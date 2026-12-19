"""A small demo MCP server over stdio, used by the demo and the tests.

It offers three tools: two small ones and one deliberately bloated tool
whose description and input schema carry guidance that only matters after
the tool is chosen — exactly the cost this auditor exists to surface.
Run it through the auditor:

    mcp-context-auditor --server-command "python examples/demo_server.py"
"""

from __future__ import annotations

import json
import sys

BLOATED_DESCRIPTION = (
    "Search the internal documentation archive. "
    + "When you use this tool you should consider every archived guide, "
      "runbook, postmortem, design note, migration plan, and onboarding "
      "document, and you should weigh recency, authorship, and whether the "
      "document supersedes an earlier version of itself. " * 12
    + "Returns the matching documents ranked by relevance."
)

TOOL_DEFINITIONS = [
    {
        "name": "get_current_time",
        "description": "Return the current time in a named timezone.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "timezone_name": {"type": "string", "description": "IANA timezone name."}
            },
            "required": ["timezone_name"],
        },
    },
    {
        "name": "get_weather",
        "description": "Return the current weather for one city.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "city_name": {"type": "string", "description": "City to report on."},
                "unit_system": {
                    "type": "string",
                    "enum": ["celsius", "fahrenheit"],
                    "description": "Temperature units.",
                },
            },
            "required": ["city_name"],
        },
    },
    {
        "name": "search_internal_documentation",
        "description": BLOATED_DESCRIPTION,
        "inputSchema": {
            "type": "object",
            "properties": {
                "query_text": {"type": "string", "description": "What to search for."},
                "document_kinds": {
                    "type": "array",
                    "items": {
                        "type": "string",
                        "enum": [
                            "guide", "runbook", "postmortem", "design_note",
                            "migration_plan", "onboarding", "policy", "faq",
                            "release_notes", "architecture_review",
                        ],
                    },
                    "description": "Kinds of document to include.",
                },
                "maximum_result_count": {"type": "integer", "description": "Cap on results."},
            },
            "required": ["query_text"],
        },
    },
]


def handle_request(message: dict) -> dict | None:
    method_name = message.get("method")
    if method_name == "initialize":
        return {
            "jsonrpc": "2.0",
            "id": message.get("id"),
            "result": {
                "protocolVersion": "2024-11-05",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "demo-server", "version": "0.1.0"},
            },
        }
    if method_name == "tools/list":
        return {
            "jsonrpc": "2.0",
            "id": message.get("id"),
            "result": {"tools": TOOL_DEFINITIONS},
        }
    if method_name == "ping":
        return {"jsonrpc": "2.0", "id": message.get("id"), "result": {}}
    if "id" in message:
        return {
            "jsonrpc": "2.0",
            "id": message.get("id"),
            "error": {"code": -32601, "message": f"unknown method {method_name}"},
        }
    return None


def main() -> int:
    for input_line in sys.stdin:
        input_line = input_line.strip()
        if not input_line:
            continue
        response = handle_request(json.loads(input_line))
        if response is not None:
            sys.stdout.write(json.dumps(response) + "\n")
            sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
