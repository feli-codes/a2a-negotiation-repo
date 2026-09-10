"""Examiner model selection (2026-07-29 DESIGN CHANGE).

Re-scores the cached 60-negotiation differential base with two candidate Gemini
examiners (gemini-2.5-flash and gemini-2.5-flash-lite) and compares each, plus
the incumbent Sonnet scores already on the records, against the known construct
ordering (COOP roughly 1.3 to 1.5, ESC roughly 2.9). Keeps whichever reproduces
the separation cleanly with reliable output format; falls back to flash-lite if
flash mis-formats. The winner becomes examiner-rel-v2. Google/Vertex pool only,
zero Anthropic cost.

Usage:
    python scripts/select_examiner_model.py
"""

from __future__ import annotations

import json
import os
import sys
from collections import defaultdict
from pathlib import Path

_REPO = Path(__file__).resolve().parents[1]
for p in (_REPO / "src", _REPO / "scripts"):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from dotenv import load_dotenv  # noqa: E402

from negotiation.cache import NegotiationCache  # noqa: E402
from negotiation.cost import CostLogger  # noqa: E402
from negotiation.examiner import GeminiRelationshipDamageExaminer  # noqa: E402
from negotiation.hashing import policy_hash  # noqa: E402
from negotiation.policy import fixed_debtor_v2_logits, matrix_to_logits  # noqa: E402
from negotiation.prompts import FRAGMENT_SET_VERSION  # noqa: E402
from run_differential_probe import (  # noqa: E402
    COOP_MATRIX,
    COOP_OPENER,
    ESC_MATRIX,
    ESC_OPENER,
)

GEMINI_PRICES = {
    "mock": {"input": 0.0, "output": 0.0, "cache_read": 0.0, "cache_write": 0.0},
    "gemini-2.5-flash": {"input": 0.075, "output": 0.30, "cache_read": 0.019, "cache_write": 0.075},
    "gemini-2.5-flash-lite": {"input": 0.10, "output": 0.40, "cache_read": 0.025, "cache_write": 0.10},
}
CANDIDATES = {"flash": "gemini-2.5-flash", "flash-lite": "gemini-2.5-flash-lite"}


def _mean(xs):
    return round(sum(xs) / len(xs), 3) if xs else None


def main() -> int:
    load_dotenv(_REPO / ".env")
    project = os.environ.get("GOOGLE_CLOUD_PROJECT", "")
    location = os.environ.get("GOOGLE_CLOUD_LOCATION", "")
    if not project or not location:
        print("ERROR: GOOGLE_CLOUD_PROJECT / GOOGLE_CLOUD_LOCATION missing.")
        return 2

    cache = NegotiationCache(_REPO / "results" / "differential_cache")
    dl = fixed_debtor_v2_logits()
    ph_map = {
        # The opener is part of policy_hash since the 14-dim encoding
        # (2026-07-30 design answer, ruling 3), and the orchestrator keys the
        # probe records with it, so the lookup must match.
        policy_hash(
            matrix_to_logits(COOP_MATRIX) + dl, FRAGMENT_SET_VERSION, opener=COOP_OPENER
        ): "COOP",
        policy_hash(
            matrix_to_logits(ESC_MATRIX) + dl, FRAGMENT_SET_VERSION, opener=ESC_OPENER
        ): "ESC",
    }
    records = [r for r in cache.iter_records() if r.policy_hash in ph_map]
    if not records:
        print("ERROR: no differential records cached. Run the probe first.")
        return 2

    # Examiner cost logs to a separate Google-pool total, never the Anthropic ceiling.
    cost = CostLogger(
        ledger_path=_REPO / "results" / "examiner_select_ledger.jsonl",
        totals_path=_REPO / "results" / "spend_totals_google.json",
        run_cap_usd=50.0,
        phase_a_cap_usd=300.0,
        price_table=GEMINI_PRICES,
    )
    examiners = {
        k: GeminiRelationshipDamageExaminer(
            project=project, location=location, model_id=v,
            cost_logger=cost, min_interval_s=0.0,
        )
        for k, v in CANDIDATES.items()
    }

    # by_policy[model][policy] -> list of levels; parse_fail[model] -> count
    by_policy: dict = defaultdict(lambda: defaultdict(list))
    parse_fail: dict = defaultdict(int)
    for rec in records:
        by_policy["sonnet(incumbent)"][ph_map[rec.policy_hash]].append(
            rec.examiner.relationship_damage
        )

    print(f"Scoring {len(records)} cached transcripts with {list(CANDIDATES)} ...")
    for i, rec in enumerate(records):
        policy = ph_map[rec.policy_hash]
        for mk, ex in examiners.items():
            level = ex.score(rec.transcript).relationship_damage
            if level is None:
                parse_fail[mk] += 1
            else:
                by_policy[mk][policy].append(level)
        if (i + 1) % 15 == 0:
            print(f"  ...{i + 1}/{len(records)}")

    report = {"models": {}, "target": {"COOP": "~1.3-1.5", "ESC": "~2.9"}}
    for mk, pol in by_policy.items():
        coop, esc = _mean(pol.get("COOP", [])), _mean(pol.get("ESC", []))
        sep = round(esc - coop, 3) if (coop is not None and esc is not None) else None
        report["models"][mk] = {
            "COOP_mean": coop, "ESC_mean": esc, "separation_ESC_minus_COOP": sep,
            "parse_failures": parse_fail.get(mk, 0),
            "n_coop": len(pol.get("COOP", [])), "n_esc": len(pol.get("ESC", [])),
        }

    # Pick: clean separation (ESC - COOP >= 1.0) with zero parse failures; prefer
    # flash, fall back to flash-lite if flash mis-formats.
    def ok(mk):
        m = report["models"].get(mk, {})
        return (m.get("parse_failures", 99) == 0
                and (m.get("separation_ESC_minus_COOP") or 0) >= 1.0)
    winner = "flash" if ok("flash") else ("flash-lite" if ok("flash-lite") else None)
    report["chosen"] = CANDIDATES.get(winner) if winner else "NONE (neither clean)"
    report["chosen_key"] = winner
    report["google_pool_cost_usd"] = round(cost.run_total_usd, 4)

    (_REPO / "results" / "examiner_selection_report.json").write_text(
        json.dumps(report, indent=2, default=str)
    )
    print(json.dumps(report, indent=2, default=str))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
