"""Offline accuracy gate for the rule-based parser (no DB, no Ollama).

For live LLM accuracy run: .venv/bin/python scripts/ai_eval.py
"""

import pytest

from tests.ai_eval.scoring import load_cases, run_case

CASES = load_cases()


@pytest.mark.parametrize("case", CASES, ids=[c["text"][:48] for c in CASES])
def test_heuristic_eval_case(case):
    result = run_case(case, use_llm=False)
    assert result.ok, "; ".join(result.problems)


def test_eval_set_is_large_enough():
    assert len(CASES) >= 50
    assert sum(1 for c in CASES if c.get("out_of_scope")) >= 3
