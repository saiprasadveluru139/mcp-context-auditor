# Changelog

## 0.1.0 — 2026-12-19

First release.

- Measure command: connect to an MCP server over stdio (`--server-command`) or read a saved `tools/list` document offline (`--catalog-file` — result object, JSON-RPC response, or bare list).
- Per-tool context cost: name, description, and input schema (canonical JSON) estimated with a documented characters-per-four estimator; tools ranked most expensive first; the library API accepts a custom counting function.
- Warnings: missing description, description above 150 estimated tokens, input schema above 300, a single tool above 500, and a whole catalog above 5% of the configured context window (default 200,000 tokens, `--context-window-token-count`).
- Reports in text, JSON, and Markdown from one report document; `--output-file` writes the JSON document alongside any form.
- CI gates: `--maximum-total-token-count`, `--save-baseline-file`, `--baseline-file` with per-tool added/removed/changed comparison, `--maximum-growth-fraction`, and `--strict`; exit codes 0 (pass), 1 (budget failed), 2 (setup error, never reported as a budget failure).
- Runnable demo (`examples/demo_server.py`, `examples/run_demo.py`): two small tools and one deliberately bloated documentation-search tool that ranks first with warnings.
