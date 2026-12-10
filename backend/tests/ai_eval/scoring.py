"""Compare parser output against labelled eval cases."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path
from typing import Any

from app.schemas.ai import AiDraft, ParseExpenseResponse
from app.services.ai_parse import AiScopeError, parse_text_with_catalog
from tests.ai_eval.catalog import TODAY, make_catalog, names_by_id

CASES_PATH = Path(__file__).with_name("cases.json")


def load_cases() -> list[dict[str, Any]]:
    return json.loads(CASES_PATH.read_text())


@dataclass
class CaseResult:
    text: str
    ok: bool
    problems: list[str] = field(default_factory=list)


def _draft_problems(index: int, draft: AiDraft, want: dict[str, Any]) -> list[str]:
    names = names_by_id()
    got = {
        "kind": draft.kind,
        "amount": draft.amount,
        "occurred_on": draft.occurred_on.isoformat(),
        "account": names.get(draft.account_id) if draft.account_id else None,
        "to_account": names.get(draft.to_account_id) if draft.to_account_id else None,
        "category": names.get(draft.category_id) if draft.category_id else None,
        "split_with": [p.name for p in draft.split_with],
        "person": draft.person.name if draft.person else None,
        "iou_direction": draft.iou_direction,
        "memory_applied": draft.memory_applied,
    }
    problems = []
    for key, expected in want.items():
        actual = got[key]
        if key == "amount":
            ok = actual is not None and Decimal(str(actual)) == Decimal(expected)
        elif key == "split_with":
            ok = sorted(actual) == sorted(expected)
        else:
            ok = actual == expected
        if not ok:
            problems.append(f"draft[{index}].{key}: want {expected!r}, got {actual!r}")
    return problems


def score_response(case: dict[str, Any], response: ParseExpenseResponse | None, scope_error: bool) -> CaseResult:
    text = case["text"]
    if case.get("out_of_scope"):
        return CaseResult(text, scope_error, [] if scope_error else ["expected out-of-scope rejection"])
    if scope_error or response is None:
        return CaseResult(text, False, ["rejected as out of scope"])
    wanted = case["drafts"]
    if len(response.drafts) != len(wanted):
        return CaseResult(text, False, [f"want {len(wanted)} drafts, got {len(response.drafts)}"])
    problems = [p for i, (d, w) in enumerate(zip(response.drafts, wanted)) for p in _draft_problems(i, d, w)]
    return CaseResult(text, not problems, problems)


def run_case(case: dict[str, Any], *, use_llm: bool) -> CaseResult:
    try:
        response = parse_text_with_catalog(case["text"], make_catalog(), today=TODAY, use_llm=use_llm)
    except AiScopeError:
        return score_response(case, None, True)
    return score_response(case, response, False)
