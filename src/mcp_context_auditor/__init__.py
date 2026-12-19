"""Measure the context-window cost of an MCP server's tool catalog."""

from .analysis import (
    CatalogContextReport,
    ToolContextCost,
    analyze_tool_catalog,
    compare_report_against_baseline,
)
from .token_estimation import estimate_token_count_for_text

__version__ = "0.1.0"

__all__ = [
    "CatalogContextReport",
    "ToolContextCost",
    "analyze_tool_catalog",
    "compare_report_against_baseline",
    "estimate_token_count_for_text",
    "__version__",
]
