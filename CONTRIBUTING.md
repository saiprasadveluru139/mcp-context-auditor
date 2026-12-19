# Contributing

Thanks for considering a contribution.

## Setup

```bash
pip install -e ".[dev]"
pytest
```

All tests must pass before a change is merged. New behaviour needs new tests, and names in the code are full descriptive words — no abbreviations a new reader would need a glossary for.

## What is most useful right now

- New transports: the stdio client is the whole transport surface today; a streamable-HTTP client with the same `list_tools` shape is the top roadmap item.
- Better estimators: a counting function backed by a specific model's tokenizer, offered as an optional extra so the core stays dependency-free.
- Reports of false warnings: a reasonable tool catalog that this auditor flags as bloated is the most valuable issue you can file. Please include the catalog file (or a minimal tool definition) that reproduces it.
- Warning rules grounded in real catalogs: if you maintain an MCP server, the per-tool numbers from a real run — shared in an issue — are how the default thresholds get better.
