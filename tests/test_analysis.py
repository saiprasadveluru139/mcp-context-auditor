from mcp_context_auditor.analysis import (
    analyze_tool_catalog,
    compare_report_against_baseline,
)
from mcp_context_auditor.report import build_report_document


def build_tool_definition(name, description, property_count=1):
    properties = {
        f"property_{index}": {"type": "string", "description": f"Property {index}."}
        for index in range(property_count)
    }
    return {
        "name": name,
        "description": description,
        "inputSchema": {"type": "object", "properties": properties},
    }


def test_tools_are_ranked_most_expensive_first():
    report = analyze_tool_catalog([
        build_tool_definition("small_tool", "Small."),
        build_tool_definition("large_tool", "Large. " * 100, property_count=5),
    ])
    assert [cost.tool_name for cost in report.tool_costs] == ["large_tool", "small_tool"]
    assert report.total_token_count == sum(
        cost.total_token_count for cost in report.tool_costs
    )


def test_fraction_of_context_window_uses_the_configured_window():
    report = analyze_tool_catalog(
        [build_tool_definition("only_tool", "x" * 400)],
        context_window_token_count=1000,
    )
    assert 0 < report.fraction_of_context_window < 1


def test_missing_description_is_warned_about():
    report = analyze_tool_catalog([build_tool_definition("quiet_tool", "")])
    assert any("no description" in warning for warning in report.tool_costs[0].warnings)


def test_long_description_and_schema_are_warned_about():
    report = analyze_tool_catalog([
        build_tool_definition("bloated_tool", "word " * 200, property_count=40)
    ])
    warning_text = " ".join(report.tool_costs[0].warnings)
    assert "description costs" in warning_text
    assert "input schema costs" in warning_text


def test_catalog_warning_fires_above_five_percent_of_the_window():
    report = analyze_tool_catalog(
        [build_tool_definition("huge_tool", "x" * 4000)],
        context_window_token_count=1000,
    )
    assert any(warning.startswith("catalog:") for warning in report.warnings)


def test_baseline_comparison_reports_added_removed_and_changed_tools():
    baseline_report = analyze_tool_catalog([
        build_tool_definition("kept_tool", "Same."),
        build_tool_definition("removed_tool", "Gone soon."),
    ])
    baseline_document = build_report_document(baseline_report)
    current_report = analyze_tool_catalog([
        build_tool_definition("kept_tool", "Same but longer now. " * 10),
        build_tool_definition("added_tool", "New."),
    ])
    comparison = compare_report_against_baseline(current_report, baseline_document)
    assert comparison.added_tool_names == ["added_tool"]
    assert comparison.removed_tool_names == ["removed_tool"]
    assert [entry["tool_name"] for entry in comparison.changed_tools] == ["kept_tool"]
    assert comparison.growth_token_count == (
        current_report.total_token_count - baseline_report.total_token_count
    )
