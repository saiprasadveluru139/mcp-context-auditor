import json
import subprocess
import sys
from pathlib import Path

from mcp_context_auditor.cli import main

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEMO_SERVER_PATH = PROJECT_ROOT / "examples" / "demo_server.py"


def write_catalog_file(tmp_path, tool_definitions):
    catalog_path = tmp_path / "catalog.json"
    catalog_path.write_text(json.dumps({"tools": tool_definitions}), encoding="utf-8")
    return catalog_path


def small_tool(name="get_weather"):
    return {
        "name": name,
        "description": "Return the current weather for one city.",
        "inputSchema": {
            "type": "object",
            "properties": {"city_name": {"type": "string"}},
            "required": ["city_name"],
        },
    }


def test_catalog_file_measurement_prints_a_text_report(tmp_path, capsys):
    catalog_path = write_catalog_file(tmp_path, [small_tool()])
    exit_code = main(["--catalog-file", str(catalog_path)])
    assert exit_code == 0
    output = capsys.readouterr().out
    assert "get_weather" in output
    assert "Tool catalog context cost" in output


def test_catalog_file_accepts_a_bare_list_and_a_json_rpc_response(tmp_path, capsys):
    bare_list_path = tmp_path / "bare.json"
    bare_list_path.write_text(json.dumps([small_tool()]), encoding="utf-8")
    assert main(["--catalog-file", str(bare_list_path), "--format", "json"]) == 0
    capsys.readouterr()
    response_path = tmp_path / "response.json"
    response_path.write_text(
        json.dumps({"jsonrpc": "2.0", "id": 2, "result": {"tools": [small_tool()]}}),
        encoding="utf-8",
    )
    assert main(["--catalog-file", str(response_path), "--format", "json"]) == 0


def test_maximum_total_budget_fails_with_exit_code_one(tmp_path, capsys):
    catalog_path = write_catalog_file(tmp_path, [small_tool()])
    exit_code = main([
        "--catalog-file", str(catalog_path),
        "--maximum-total-token-count", "1",
    ])
    assert exit_code == 1
    assert "budget failed" in capsys.readouterr().err


def test_missing_source_is_a_setup_error(tmp_path, capsys):
    assert main([]) == 2
    assert main(["--catalog-file", str(tmp_path / "does_not_exist.json")]) == 2


def test_growth_fraction_without_a_baseline_is_a_setup_error(tmp_path):
    catalog_path = write_catalog_file(tmp_path, [small_tool()])
    assert main([
        "--catalog-file", str(catalog_path),
        "--maximum-growth-fraction", "0.1",
    ]) == 2


def test_baseline_round_trip_and_growth_gate(tmp_path, capsys):
    baseline_path = tmp_path / "baseline.json"
    catalog_path = write_catalog_file(tmp_path, [small_tool()])
    assert main([
        "--catalog-file", str(catalog_path),
        "--save-baseline-file", str(baseline_path),
    ]) == 0
    capsys.readouterr()
    grown_catalog_path = write_catalog_file(tmp_path, [
        small_tool(),
        small_tool("another_tool"),
    ])
    exit_code = main([
        "--catalog-file", str(grown_catalog_path),
        "--baseline-file", str(baseline_path),
        "--maximum-growth-fraction", "0.10",
    ])
    assert exit_code == 1
    output = capsys.readouterr().out
    assert "added tool: another_tool" in output


def test_live_demo_server_measurement_ranks_the_bloated_tool_first(capsys):
    exit_code = main([
        "--server-command", f"{sys.executable} {DEMO_SERVER_PATH}",
        "--format", "json",
    ])
    assert exit_code == 0
    document = json.loads(capsys.readouterr().out)
    assert document["tool_costs"][0]["tool_name"] == "search_internal_documentation"
    assert document["tool_costs"][0]["warnings"]


def test_demo_script_passes():
    completed_process = subprocess.run(
        [sys.executable, str(PROJECT_ROOT / "examples" / "run_demo.py")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed_process.returncode == 0, completed_process.stdout + completed_process.stderr
    assert "demo checks passed" in completed_process.stdout
