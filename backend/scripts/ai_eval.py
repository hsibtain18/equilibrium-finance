"""Score the parser against tests/ai_eval/cases.json.

Usage (from backend/):
    .venv/bin/python scripts/ai_eval.py            # LLM + heuristic merge (needs Ollama running)
    .venv/bin/python scripts/ai_eval.py --offline  # heuristic only
    .venv/bin/python scripts/ai_eval.py --verbose  # print each failure
"""

from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import settings  # noqa: E402
from app.services.ai_parse import check_llm_reachable  # noqa: E402
from tests.ai_eval.scoring import load_cases, run_case  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--offline", action="store_true", help="heuristic only, skip Ollama")
    parser.add_argument("--verbose", "-v", action="store_true")
    args = parser.parse_args()

    use_llm = not args.offline
    if use_llm and not check_llm_reachable():
        print(f"Ollama not reachable at {settings.llm_base_url}. Start it or pass --offline.")
        return 2

    cases = load_cases()
    passed = 0
    started = time.perf_counter()
    for case in cases:
        result = run_case(case, use_llm=use_llm)
        passed += result.ok
        if not result.ok and args.verbose:
            print(f"FAIL {result.text!r}\n     " + "\n     ".join(result.problems))
    elapsed = time.perf_counter() - started
    mode = f"LLM {settings.llm_model}" if use_llm else "offline heuristic"
    print(f"{mode}: {passed}/{len(cases)} passed ({passed / len(cases):.0%}) in {elapsed:.1f}s")
    return 0 if passed == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
