"""Estimate how many tokens a piece of text will occupy in a context window.

There is no single tokenizer shared by every model, and this package does
not take a dependency on any one vendor's tokenizer. The estimator is a
documented, replaceable heuristic: one token is estimated per four
characters of text, rounded up, which tracks English prose and JSON well
enough to compare tools against each other and against a budget. Every
report names this estimator, and callers may supply their own counting
function to the analysis entry point when they need a specific model's
exact count.
"""

from __future__ import annotations

import json
import math
from typing import Any, Callable

CHARACTERS_PER_ESTIMATED_TOKEN = 4

TokenCountingFunction = Callable[[str], int]


def estimate_token_count_for_text(text: str) -> int:
    """Return the estimated token count for one piece of text."""
    if not text:
        return 0
    return max(1, math.ceil(len(text) / CHARACTERS_PER_ESTIMATED_TOKEN))


def serialize_value_as_canonical_json(value: Any) -> str:
    """Serialize a value as canonical JSON (sorted keys, compact separators)."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def estimate_token_count_for_value(value: Any) -> int:
    """Return the estimated token count for a JSON value, by its canonical form."""
    return estimate_token_count_for_text(serialize_value_as_canonical_json(value))
