"""Command-line interface: measure an MCP tool catalog's context cost.

Exit codes: 0 means the catalog was measured and every budget passed;
1 means a budget, a baseline growth limit, or (with ``--strict``) a
warning failed the audit; 2 means a setup error — the server could not be
reached, the catalog file could not be read, or the arguments do not
describe a measurable catalog. Setup errors are never reported as budget
failures.
"""

from __future__ import annotations

import argparse
import json
import shlex
import sys
from pathlib import Path

from .analysis import (
    DEFAULT_CONTEXT_WINDOW_TOKEN_COUNT,
    analyze_tool_catalog,
    compare_report_against_baseline,
)
from .client import (
    ServerCommunicationError,
    StandardInputOutputServerClient,
    load_tool_definitions_from_catalog_file,
)
from .http_client import (
    StreamableHttpServerClient,
    parse_additional_request_headers,
)
from .report import (
    build_report_document,
    render_report_as_json,
    render_report_as_markdown,
    render_report_as_text,
)


def build_argument_parser() -> argparse.ArgumentParser:
    argument_parser = argparse.ArgumentParser(
        prog="mcp-context-auditor",
        description=(
            "Measure how many context-window tokens an MCP server's tool "
            "catalog costs before the user has typed anything, rank the "
            "tools by cost, and gate CI against budgets and a baseline."
        ),
    )
    argument_parser.add_argument(
        "--server-command",
        default=None,
        help="command that launches the MCP server over stdio, quoted as one string",
    )
    argument_parser.add_argument(
        "--catalog-file",
        default=None,
        help="path to a saved tools/list document (JSON) to measure offline instead of a live server",
    )
    argument_parser.add_argument(
        "--server-url",
        default=None,
        help="URL of an MCP server speaking streamable HTTP, for example http://127.0.0.1:8765/mcp",
    )
    argument_parser.add_argument(
        "--header",
        action="append",
        default=[],
        metavar="'Name: value'",
        help="extra HTTP header to send with every --server-url request (repeatable; values are never written into reports)",
    )
    argument_parser.add_argument(
        "--context-window-token-count",
        type=int,
        default=DEFAULT_CONTEXT_WINDOW_TOKEN_COUNT,
        help=f"context window size the catalog is measured against (default {DEFAULT_CONTEXT_WINDOW_TOKEN_COUNT})",
    )
    argument_parser.add_argument(
        "--format",
        choices=["text", "json", "markdown"],
        default="text",
        help="report form (default text)",
    )
    argument_parser.add_argument(
        "--output-file",
        default=None,
        help="also write the JSON report document to this path",
    )
    argument_parser.add_argument(
        "--save-baseline-file",
        default=None,
        help="write the JSON report document to this path as a baseline for later runs",
    )
    argument_parser.add_argument(
        "--baseline-file",
        default=None,
        help="path to a baseline JSON report from an earlier run to compare against",
    )
    argument_parser.add_argument(
        "--maximum-total-token-count",
        type=int,
        default=None,
        help="fail (exit 1) when the catalog costs more than this many tokens in total",
    )
    argument_parser.add_argument(
        "--maximum-growth-fraction",
        type=float,
        default=None,
        help="with --baseline-file, fail (exit 1) when the catalog grew by more than this fraction (for example 0.10)",
    )
    argument_parser.add_argument(
        "--strict",
        action="store_true",
        help="fail (exit 1) when any warning is reported",
    )
    return argument_parser


def main(argument_list: list[str] | None = None) -> int:
    argument_parser = build_argument_parser()
    arguments = argument_parser.parse_args(argument_list)

    selected_source_count = sum(
        bool(selected_source)
        for selected_source in (
            arguments.server_command,
            arguments.catalog_file,
            arguments.server_url,
        )
    )
    if selected_source_count != 1:
        print(
            "error: give exactly one of --server-command, --catalog-file, "
            "or --server-url",
            file=sys.stderr,
        )
        return 2
    if arguments.header and not arguments.server_url:
        print(
            "error: --header only applies with --server-url",
            file=sys.stderr,
        )
        return 2
    if arguments.maximum_growth_fraction is not None and not arguments.baseline_file:
        print(
            "error: --maximum-growth-fraction needs --baseline-file",
            file=sys.stderr,
        )
        return 2
    if arguments.context_window_token_count <= 0:
        print("error: --context-window-token-count must be positive", file=sys.stderr)
        return 2

    try:
        if arguments.catalog_file:
            tool_definitions = load_tool_definitions_from_catalog_file(arguments.catalog_file)
        elif arguments.server_url:
            http_server_client = StreamableHttpServerClient(
                arguments.server_url,
                additional_request_headers=parse_additional_request_headers(
                    arguments.header
                ),
            )
            tool_definitions = http_server_client.list_tools()
        else:
            server_client = StandardInputOutputServerClient(
                shlex.split(arguments.server_command)
            )
            tool_definitions = server_client.list_tools()
    except ServerCommunicationError as error:
        print(f"error: {error}", file=sys.stderr)
        return 2

    report = analyze_tool_catalog(
        tool_definitions,
        context_window_token_count=arguments.context_window_token_count,
    )

    baseline_comparison = None
    if arguments.baseline_file:
        try:
            baseline_document = json.loads(
                Path(arguments.baseline_file).read_text(encoding="utf-8")
            )
        except (OSError, json.JSONDecodeError) as error:
            print(f"error: could not read the baseline file: {error}", file=sys.stderr)
            return 2
        baseline_comparison = compare_report_against_baseline(report, baseline_document)

    if arguments.format == "json":
        rendered_report = render_report_as_json(report, baseline_comparison)
    elif arguments.format == "markdown":
        rendered_report = render_report_as_markdown(report, baseline_comparison)
    else:
        rendered_report = render_report_as_text(report, baseline_comparison)
    sys.stdout.write(rendered_report)

    report_document = build_report_document(report, baseline_comparison)
    for output_path in (arguments.output_file, arguments.save_baseline_file):
        if output_path:
            try:
                Path(output_path).write_text(
                    json.dumps(report_document, indent=2) + "\n", encoding="utf-8"
                )
            except OSError as error:
                print(f"error: could not write {output_path}: {error}", file=sys.stderr)
                return 2

    audit_failed = False
    if (
        arguments.maximum_total_token_count is not None
        and report.total_token_count > arguments.maximum_total_token_count
    ):
        print(
            f"budget failed: the catalog costs an estimated {report.total_token_count} "
            f"tokens, above the maximum of {arguments.maximum_total_token_count}",
            file=sys.stderr,
        )
        audit_failed = True
    if (
        baseline_comparison is not None
        and arguments.maximum_growth_fraction is not None
        and baseline_comparison.growth_fraction > arguments.maximum_growth_fraction
    ):
        print(
            f"budget failed: the catalog grew by "
            f"{baseline_comparison.growth_fraction:.1%}, above the maximum of "
            f"{arguments.maximum_growth_fraction:.1%}",
            file=sys.stderr,
        )
        audit_failed = True
    if arguments.strict and report.warnings:
        print("budget failed: --strict is on and warnings were reported", file=sys.stderr)
        audit_failed = True
    return 1 if audit_failed else 0


if __name__ == "__main__":
    raise SystemExit(main())
