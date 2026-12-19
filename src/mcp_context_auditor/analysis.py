"""Measure the context-window cost of an MCP server's tool catalog.

When a client connects to an MCP server it loads every tool's name,
description, and input schema into the model's context window before the
user has typed anything. With several servers connected, that catalog can
consume a large share of the window. This module measures that cost tool
by tool, flags the entries that dominate it, and compares a measurement
against budgets and against a saved baseline.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .token_estimation import (
    TokenCountingFunction,
    estimate_token_count_for_text,
    estimate_token_count_for_value,
)

DEFAULT_CONTEXT_WINDOW_TOKEN_COUNT = 200_000
DEFAULT_DESCRIPTION_WARNING_TOKEN_COUNT = 150
DEFAULT_SCHEMA_WARNING_TOKEN_COUNT = 300
DEFAULT_TOOL_WARNING_TOKEN_COUNT = 500
DEFAULT_CATALOG_WARNING_FRACTION_OF_CONTEXT_WINDOW = 0.05


@dataclass
class ToolContextCost:
    """The measured context cost of one tool definition."""

    tool_name: str
    description_token_count: int
    input_schema_token_count: int
    total_token_count: int
    warnings: list[str] = field(default_factory=list)


@dataclass
class CatalogContextReport:
    """The measured context cost of a whole tool catalog."""

    tool_costs: list[ToolContextCost]
    total_token_count: int
    context_window_token_count: int
    estimator_description: str = "characters divided by four, rounded up"

    @property
    def fraction_of_context_window(self) -> float:
        if self.context_window_token_count <= 0:
            return 0.0
        return self.total_token_count / self.context_window_token_count

    @property
    def warnings(self) -> list[str]:
        collected_warnings: list[str] = []
        for tool_cost in self.tool_costs:
            for warning in tool_cost.warnings:
                collected_warnings.append(f"{tool_cost.tool_name}: {warning}")
        catalog_warning_threshold = (
            self.context_window_token_count
            * DEFAULT_CATALOG_WARNING_FRACTION_OF_CONTEXT_WINDOW
        )
        if self.total_token_count > catalog_warning_threshold:
            collected_warnings.append(
                f"catalog: the whole catalog costs an estimated "
                f"{self.total_token_count} tokens, more than "
                f"{DEFAULT_CATALOG_WARNING_FRACTION_OF_CONTEXT_WINDOW:.0%} of the "
                f"{self.context_window_token_count}-token context window"
            )
        return collected_warnings


def analyze_tool_catalog(
    tool_definitions: list[dict[str, Any]],
    context_window_token_count: int = DEFAULT_CONTEXT_WINDOW_TOKEN_COUNT,
    token_counting_function: TokenCountingFunction = estimate_token_count_for_text,
) -> CatalogContextReport:
    """Measure every tool in a catalog and return the ranked report.

    Tools are ranked most expensive first, so the entries worth trimming
    are at the top of every report form.
    """
    tool_costs: list[ToolContextCost] = []
    for tool_definition in tool_definitions:
        tool_name = str(tool_definition.get("name") or "<unnamed tool>")
        description = str(tool_definition.get("description") or "")
        input_schema = tool_definition.get("inputSchema") or {}
        description_token_count = token_counting_function(description)
        input_schema_token_count = estimate_token_count_for_value(input_schema) \
            if token_counting_function is estimate_token_count_for_text \
            else token_counting_function(_canonical_schema_text(input_schema))
        total_token_count = (
            token_counting_function(tool_name)
            + description_token_count
            + input_schema_token_count
        )
        warnings: list[str] = []
        if not description:
            warnings.append("the tool has no description, so the model must guess when to use it")
        if description_token_count > DEFAULT_DESCRIPTION_WARNING_TOKEN_COUNT:
            warnings.append(
                f"the description costs an estimated {description_token_count} tokens "
                f"(warning above {DEFAULT_DESCRIPTION_WARNING_TOKEN_COUNT}); "
                "descriptions are loaded on every request, so trim wording that "
                "only matters after the tool is chosen"
            )
        if input_schema_token_count > DEFAULT_SCHEMA_WARNING_TOKEN_COUNT:
            warnings.append(
                f"the input schema costs an estimated {input_schema_token_count} tokens "
                f"(warning above {DEFAULT_SCHEMA_WARNING_TOKEN_COUNT}); "
                "consider splitting the tool or moving long guidance out of "
                "property descriptions"
            )
        if total_token_count > DEFAULT_TOOL_WARNING_TOKEN_COUNT:
            warnings.append(
                f"the tool costs an estimated {total_token_count} tokens in total "
                f"(warning above {DEFAULT_TOOL_WARNING_TOKEN_COUNT})"
            )
        tool_costs.append(ToolContextCost(
            tool_name=tool_name,
            description_token_count=description_token_count,
            input_schema_token_count=input_schema_token_count,
            total_token_count=total_token_count,
            warnings=warnings,
        ))
    tool_costs.sort(key=lambda tool_cost: tool_cost.total_token_count, reverse=True)
    return CatalogContextReport(
        tool_costs=tool_costs,
        total_token_count=sum(tool_cost.total_token_count for tool_cost in tool_costs),
        context_window_token_count=context_window_token_count,
    )


def _canonical_schema_text(input_schema: Any) -> str:
    from .token_estimation import serialize_value_as_canonical_json

    return serialize_value_as_canonical_json(input_schema)


@dataclass
class BaselineComparison:
    """How a current measurement compares with a saved baseline."""

    baseline_total_token_count: int
    current_total_token_count: int
    added_tool_names: list[str]
    removed_tool_names: list[str]
    changed_tools: list[dict[str, Any]]

    @property
    def growth_token_count(self) -> int:
        return self.current_total_token_count - self.baseline_total_token_count

    @property
    def growth_fraction(self) -> float:
        if self.baseline_total_token_count <= 0:
            return 0.0 if self.current_total_token_count == 0 else float("inf")
        return self.growth_token_count / self.baseline_total_token_count


def compare_report_against_baseline(
    current_report: CatalogContextReport,
    baseline_document: dict[str, Any],
) -> BaselineComparison:
    """Compare a report against a baseline document written by an earlier run."""
    baseline_tool_costs = baseline_document.get("tool_costs") or []
    baseline_costs_by_name = {
        str(entry.get("tool_name")): int(entry.get("total_token_count") or 0)
        for entry in baseline_tool_costs
    }
    current_costs_by_name = {
        tool_cost.tool_name: tool_cost.total_token_count
        for tool_cost in current_report.tool_costs
    }
    changed_tools: list[dict[str, Any]] = []
    for tool_name in sorted(set(baseline_costs_by_name) & set(current_costs_by_name)):
        if baseline_costs_by_name[tool_name] != current_costs_by_name[tool_name]:
            changed_tools.append({
                "tool_name": tool_name,
                "baseline_total_token_count": baseline_costs_by_name[tool_name],
                "current_total_token_count": current_costs_by_name[tool_name],
                "difference_token_count": (
                    current_costs_by_name[tool_name] - baseline_costs_by_name[tool_name]
                ),
            })
    return BaselineComparison(
        baseline_total_token_count=int(baseline_document.get("total_token_count") or 0),
        current_total_token_count=current_report.total_token_count,
        added_tool_names=sorted(set(current_costs_by_name) - set(baseline_costs_by_name)),
        removed_tool_names=sorted(set(baseline_costs_by_name) - set(current_costs_by_name)),
        changed_tools=changed_tools,
    )
