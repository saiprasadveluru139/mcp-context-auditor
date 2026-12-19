"""Render a catalog context report as text, Markdown, or JSON."""

from __future__ import annotations

import json
from typing import Any

from .analysis import BaselineComparison, CatalogContextReport


def build_report_document(
    report: CatalogContextReport,
    baseline_comparison: BaselineComparison | None = None,
) -> dict[str, Any]:
    """Build the JSON-serializable document behind every report form."""
    document: dict[str, Any] = {
        "format_version": 1,
        "estimator": report.estimator_description,
        "context_window_token_count": report.context_window_token_count,
        "total_token_count": report.total_token_count,
        "fraction_of_context_window": round(report.fraction_of_context_window, 6),
        "tool_costs": [
            {
                "tool_name": tool_cost.tool_name,
                "description_token_count": tool_cost.description_token_count,
                "input_schema_token_count": tool_cost.input_schema_token_count,
                "total_token_count": tool_cost.total_token_count,
                "warnings": list(tool_cost.warnings),
            }
            for tool_cost in report.tool_costs
        ],
        "warnings": report.warnings,
    }
    if baseline_comparison is not None:
        document["baseline_comparison"] = {
            "baseline_total_token_count": baseline_comparison.baseline_total_token_count,
            "current_total_token_count": baseline_comparison.current_total_token_count,
            "growth_token_count": baseline_comparison.growth_token_count,
            "growth_fraction": (
                None
                if baseline_comparison.growth_fraction == float("inf")
                else round(baseline_comparison.growth_fraction, 6)
            ),
            "added_tool_names": baseline_comparison.added_tool_names,
            "removed_tool_names": baseline_comparison.removed_tool_names,
            "changed_tools": baseline_comparison.changed_tools,
        }
    return document


def render_report_as_json(report: CatalogContextReport, baseline_comparison=None) -> str:
    return json.dumps(build_report_document(report, baseline_comparison), indent=2) + "\n"


def render_report_as_text(report: CatalogContextReport, baseline_comparison=None) -> str:
    lines = [
        f"Tool catalog context cost: an estimated {report.total_token_count} tokens "
        f"across {len(report.tool_costs)} tools "
        f"({report.fraction_of_context_window:.1%} of a "
        f"{report.context_window_token_count}-token context window, "
        f"estimator: {report.estimator_description})",
        "",
        "Most expensive tools first:",
    ]
    for tool_cost in report.tool_costs:
        lines.append(
            f"  {tool_cost.tool_name}: {tool_cost.total_token_count} tokens "
            f"(description {tool_cost.description_token_count}, "
            f"input schema {tool_cost.input_schema_token_count})"
        )
    warnings = report.warnings
    if warnings:
        lines.append("")
        lines.append("Warnings:")
        for warning in warnings:
            lines.append(f"  - {warning}")
    if baseline_comparison is not None:
        lines.append("")
        lines.append(
            f"Baseline: {baseline_comparison.baseline_total_token_count} tokens; "
            f"growth {baseline_comparison.growth_token_count:+d} tokens "
            f"({baseline_comparison.growth_fraction:+.1%})"
        )
        for tool_name in baseline_comparison.added_tool_names:
            lines.append(f"  - added tool: {tool_name}")
        for tool_name in baseline_comparison.removed_tool_names:
            lines.append(f"  - removed tool: {tool_name}")
        for changed_tool in baseline_comparison.changed_tools:
            lines.append(
                f"  - changed tool: {changed_tool['tool_name']} "
                f"{changed_tool['baseline_total_token_count']} -> "
                f"{changed_tool['current_total_token_count']} tokens"
            )
    return "\n".join(lines) + "\n"


def render_report_as_markdown(report: CatalogContextReport, baseline_comparison=None) -> str:
    lines = [
        "# MCP tool catalog context cost",
        "",
        f"An estimated **{report.total_token_count} tokens** across "
        f"{len(report.tool_costs)} tools — "
        f"{report.fraction_of_context_window:.1%} of a "
        f"{report.context_window_token_count}-token context window "
        f"(estimator: {report.estimator_description}).",
        "",
        "| Tool | Total tokens | Description tokens | Input schema tokens |",
        "| --- | ---: | ---: | ---: |",
    ]
    for tool_cost in report.tool_costs:
        lines.append(
            f"| {tool_cost.tool_name} | {tool_cost.total_token_count} | "
            f"{tool_cost.description_token_count} | {tool_cost.input_schema_token_count} |"
        )
    warnings = report.warnings
    if warnings:
        lines.append("")
        lines.append("## Warnings")
        lines.append("")
        for warning in warnings:
            lines.append(f"- {warning}")
    if baseline_comparison is not None:
        lines.append("")
        lines.append("## Baseline comparison")
        lines.append("")
        lines.append(
            f"Baseline {baseline_comparison.baseline_total_token_count} tokens; "
            f"growth {baseline_comparison.growth_token_count:+d} tokens "
            f"({baseline_comparison.growth_fraction:+.1%})."
        )
    return "\n".join(lines) + "\n"
