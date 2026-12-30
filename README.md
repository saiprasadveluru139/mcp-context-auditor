# mcp-context-auditor

Measure how many context-window tokens an MCP server's tool catalog costs — before the user has typed anything.

When a client connects to a Model Context Protocol server, it loads every tool's name, description, and input schema into the model's context window on every request. Connect five servers and the catalog alone can eat a large share of the window, crowding out the actual work. Server authors have no easy way to see that cost, and no CI gate when a description edit quietly doubles it.

`mcp-context-auditor` connects to a server — over stdio or streamable HTTP — (or reads a saved `tools/list` document), estimates the token cost of each tool, ranks them most expensive first, warns about the entries that dominate the catalog, and can fail CI when the total passes a budget or grows past a saved baseline.

## Install

```bash
pip install mcp-context-auditor
```

Or from a checkout:

```bash
pip install -e ".[dev]"
```

Requires Python 3.11 or newer. No runtime dependencies — the standard library only.

## Quickstart

Measure a live server launched over stdio:

```bash
mcp-context-auditor --server-command "python examples/demo_server.py"
```

```text
Tool catalog context cost: an estimated 1004 tokens across 3 tools (0.5% of a 200000-token context window, estimator: characters divided by four, rounded up)

Most expensive tools first:
  search_internal_documentation: 887 tokens (description 768, input schema 111)
  get_weather: 69 tokens (description 10, input schema 56)
  get_current_time: 48 tokens (description 11, input schema 33)

Warnings:
  - search_internal_documentation: the description costs an estimated 768 tokens (warning above 150); descriptions are loaded on every request, so trim wording that only matters after the tool is chosen
  - search_internal_documentation: the tool costs an estimated 887 tokens in total (warning above 500)
```

(Actual output of the bundled demo server, verified with `python examples/run_demo.py`.)

Measure a saved catalog offline — for example a `tools/list` response you committed to your repository:

```bash
mcp-context-auditor --catalog-file catalog.json --format markdown
```

The catalog file may hold the `tools/list` result object (`{"tools": [...]}`), a full JSON-RPC response carrying that result, or a bare list of tool definitions.

Measure a remote server over streamable HTTP instead:

```bash
mcp-context-auditor --server-url http://127.0.0.1:8765/mcp
```

Responses may come back as plain JSON or as a server-sent-events stream; a session identifier the server assigns is sent back on later requests, as the transport requires. When the endpoint needs a header (for example an authorization token), pass it with the repeatable `--header 'Name: value'` option — header values are sent with every request and are never written into reports or baselines:

```bash
mcp-context-auditor --server-url https://example.com/mcp --header 'Authorization: Bearer …'
```

The older HTTP-with-server-sent-events transport (a long-lived GET stream with a separate posting endpoint) is not supported; a server that only speaks it is reported as a setup error (exit 2). A bundled HTTP demo server (`examples/demo_http_server.py`) serves the same three tools as the stdio demo, and measuring it gives the identical report.

## Gate CI against a budget and a baseline

Save a baseline from a known-good catalog:

```bash
mcp-context-auditor --server-command "python my_server.py" --save-baseline-file context-baseline.json
```

Then fail a later build when the catalog grows by more than 10%, or past an absolute budget:

```bash
mcp-context-auditor --server-command "python my_server.py" \
  --baseline-file context-baseline.json \
  --maximum-growth-fraction 0.10 \
  --maximum-total-token-count 8000
```

Add `--strict` to also fail when any warning is reported (a missing description, an oversized description or schema, or a catalog above 5% of the context window).

## Reports

`--format` accepts `text` (default), `json`, and `markdown` (paste-ready for a pull request). `--output-file <path>` also writes the JSON report document — the same document a baseline file is made of — wherever the report is printed.

## How tokens are estimated

There is no single tokenizer shared by every model, and this tool takes no vendor dependency. The built-in estimator counts **one token per four characters, rounded up**, applied to the tool name, the description, and the input schema serialized as canonical JSON (sorted keys, compact separators). That tracks English prose and JSON well enough to compare tools against each other and against a budget, and every report names the estimator it used. Treat the numbers as comparisons, not as a specific model's exact count. The library API accepts a custom counting function (`analyze_tool_catalog(..., token_counting_function=...)`) when you need one model's exact tokenizer.

## Exit codes

| Code | Meaning |
| --- | --- |
| 0 | The catalog was measured and every budget passed |
| 1 | A budget, a baseline growth limit, or a `--strict` warning failed the audit |
| 2 | Setup error: the server could not be reached, the catalog file could not be read, or the arguments do not describe a measurable catalog |

Setup errors are never reported as budget failures, so CI output stays honest about what went wrong.

## Library use

```python
from mcp_context_auditor import analyze_tool_catalog

report = analyze_tool_catalog(tool_definitions, context_window_token_count=200_000)
print(report.total_token_count, report.fraction_of_context_window)
for tool_cost in report.tool_costs:
    print(tool_cost.tool_name, tool_cost.total_token_count, tool_cost.warnings)
```

## Demo

```bash
python examples/run_demo.py
```

The demo server offers two small tools and one deliberately bloated documentation-search tool; the demo asserts the bloated tool ranks first and carries warnings.

## Roadmap

- Reading the server to measure from an MCP client configuration file (`.mcp.json`, VS Code, Codex dialects).
- Per-model exact tokenizers as optional extras.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). New warnings, report forms, and transport support are all welcome; a false warning on a reasonable catalog is a bug worth filing.

## License

MIT — see [LICENSE](LICENSE).
