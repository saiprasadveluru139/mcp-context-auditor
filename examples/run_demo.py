"""Run the auditor against the bundled demo server and check the outcome.

The demo asserts the shape of the result: the bloated documentation
search tool is the most expensive entry, it carries warnings, and the
small time tool is the cheapest.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from mcp_context_auditor import analyze_tool_catalog
from mcp_context_auditor.client import StandardInputOutputServerClient
from mcp_context_auditor.report import render_report_as_text


def main() -> int:
    demo_server_path = Path(__file__).resolve().parent / "demo_server.py"
    server_client = StandardInputOutputServerClient(
        [sys.executable, str(demo_server_path)]
    )
    tool_definitions = server_client.list_tools()
    report = analyze_tool_catalog(tool_definitions)
    print(render_report_as_text(report), end="")
    assert report.tool_costs[0].tool_name == "search_internal_documentation", (
        "the bloated tool should rank first"
    )
    assert report.tool_costs[0].warnings, "the bloated tool should carry warnings"
    assert report.tool_costs[-1].tool_name == "get_current_time", (
        "the smallest tool should rank last"
    )
    print("demo checks passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
