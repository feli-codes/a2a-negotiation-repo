"""The matched-cells register. Zero cost, no API call, seal untouched.

Writes results/matched_cells_register.json: one row per cached negotiation
record under results/test_eval_cache, carrying the record's identity, its
policy labels across all four test-evaluation reports, its stored
protocol-violation flag and reason, its derived outcome and its creditor
reward re-scored at w_rel=0.30 through the existing `reward.score` machinery.

It exists as the evidence base for the 2026-09-02 exclusion review, which
opened two figures on which the authoritative test-side pass and a design-layer
ad hoc pipeline disagree; both disagreements trace to a single
protocol-violation record on one side of a paired comparison. Every record is
enumerated, the five flagged ones isolated, and each disputed figure recomputed
under all three candidate conventions. Nothing is decided here.

Seal discipline: split membership and strata come from data/splits.json through
`splits.load_split_assignment` (a pure read) joined against data/benchmark.json,
via `test_eval_loader.test_scenario_strata`. `load_scenarios(split="test")` is
NEVER called, so results/test_set_ledger.md is not appended to.

Usage:
    python scripts/build_matched_cells_register.py
    python scripts/build_matched_cells_register.py --b 200 --no-dumps
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Optional, Sequence

_REPO = Path(__file__).resolve().parents[1]
if str(_REPO / "src") not in sys.path:
    sys.path.insert(0, str(_REPO / "src"))

from negotiation.analysis import (  # noqa: E402
    DEFAULT_B,
    DEFAULT_BOOTSTRAP_SEED,
    ROUND_CAP,
    W_REL_TUNED,
    BootstrapUnit,
    two_stage_stratified_bootstrap,
)
from negotiation.cache import NegotiationCache  # noqa: E402
from negotiation.config import load_weights, with_w_rel  # noqa: E402
from negotiation.matching import (  # noqa: E402
    Cell,
    MatchedCells,
    matched_cells,
)
from negotiation.reward import score as reward_score  # noqa: E402
from negotiation.schemas import CachedRecord  # noqa: E402
from negotiation.test_eval_loader import (  # noqa: E402
    TestEvalReport,
    TestEvalRow,
    load_test_eval_report,
    test_scenario_strata,
)

REPORT_FILES: tuple[str, ...] = (
    "test_eval_real_report.json",
    "test_eval_real_s3_report.json",
    "phase_b_steps12_real_report.json",
    "phase_b_coop_cross_real_report.json",
)

CACHE_DIRNAME = "test_eval_cache"
REGISTER_NAME = "matched_cells_register.json"
DUMP_DIRNAME = "exclusion_review"

#: The settlement-dominance pass counted five flagged records. A different
#: count is reported as a discrepancy; nothing is adjusted to meet it.
EXPECTED_N_VIOLATIONS = 5

#: The full record count the cache is expected to hold.
EXPECTED_N_RECORDS = 2294

S3_SEEDS: tuple[int, ...] = (1, 2, 3)

DUMP_FOOTER = (
    "DESIGN-LAYER RULING, 2026-09-02: VARIANT 1 IS FINAL. The flagged record of "
    "this cell aborted mid-negotiation on an unparseable tool call, which is a "
    "machinery fault on the decision rule of the 2026-09-02 brief and not a "
    "round-cap outcome, so the exclusion stands and the cell is dropped from "
    "BOTH sides of the comparison. Recorded in DEVIATIONS.md D7."
)


# ===========================================================================
# The violation-logic write-up, quoted into the register verbatim
# ===========================================================================

VIOLATION_LOGIC: dict = {
    "summary": (
        "A protocol violation is DECIDED AT NEGOTIATION TIME and STORED IN THE "
        "RECORD. It is never recomputed at analysis time: every analysis path "
        "reads the stored flag. One code path decides it, "
        "orchestrator._drive_turn, and it can emit exactly one reason per "
        "failure, drawn from a small closed set of guard rules."
    ),
    "where_decided": {
        "function": "negotiation.orchestrator._drive_turn",
        "file": "src/negotiation/orchestrator.py:125-190",
        "signature": (
            "def _drive_turn(*, client: LLMClient, role: str, state: str, "
            "scenario: dict, turn_index: int, seed: int, "
            "standing_offer: Optional[dict], dialogue_so_far: list[dict], "
            "cost_logger, negotiation_id: str, negotiator_model_id: str) -> "
            "tuple[Optional[Turn], int, int, list[str], Optional[str]]"
        ),
        "mechanism": (
            "The turn is attempted up to MAX_GUARD_RETRIES + 1 = 3 times "
            "(MAX_GUARD_RETRIES = 2). Each attempt can raise GuardViolation "
            "from two places: the client, while parsing the model's tool call "
            "(schema-level), and orchestrator._validate_action, on the parsed "
            "action (protocol-level). Every failure appends the current "
            "tactical state to retry_states and re-prompts with a corrective "
            "note. On exhaustion the function returns turn=None and the LAST "
            "rule string as its fifth element; that string is the violation."
        ),
    },
    "where_written": {
        "creditor": (
            "negotiation.orchestrator._creditor_node, "
            "src/negotiation/orchestrator.py:328-333: sets "
            "resolution = Resolution.PROTOCOL_VIOLATION and "
            "protocol_violation_reason = f\"creditor turn {turn_index}: "
            "{violation}\", then returns immediately (the turn is NOT appended "
            "to the transcript, so the transcript is truncated at the failure)."
        ),
        "debtor": (
            "negotiation.orchestrator._debtor_node, "
            "src/negotiation/orchestrator.py:369-374: the same, with the "
            "\"debtor turn {turn_index}: \" prefix."
        ),
        "packed_into_the_record": (
            "negotiation.orchestrator._pack_record, "
            "src/negotiation/orchestrator.py:536-616 (the DerivedOutcomes construction at :562-570), writes "
            "DerivedOutcomes(resolution=..., protocol_violation_reason=..., "
            "guard_retries=..., retry_states=...) into the CachedRecord. So "
            "the flag IS stored inside each cached record, as "
            "derived_outcomes.resolution == \"protocol_violation\" with "
            "derived_outcomes.protocol_violation_reason, exactly as the brief "
            "expected. Schema: negotiation.schemas.Resolution "
            "(src/negotiation/schemas.py:48-52) and "
            "negotiation.schemas.DerivedOutcomes "
            "(src/negotiation/schemas.py:61-78)."
        ),
        "examiner": (
            "negotiation.orchestrator._examiner_node, "
            "src/negotiation/orchestrator.py:391-401, SKIPS the mock brief "
            "scorer on a protocol_violation. The sealed test evaluation ran "
            "its examiner as a separate batch pass, so the flagged test-eval "
            "records DO carry an examiner score (ran=true, "
            "relationship_damage populated); this is stated because it decides "
            "whether a reclassified score would carry a relationship penalty, "
            "and it does."
        ),
    },
    "reason_strings": {
        "note": (
            "The stored reason is always \"<role> turn <turn_index>: <rule>\". "
            "The <rule> half is the GuardViolation.rule string of the LAST "
            "failed attempt, and there are exactly two sources for it."
        ),
        "protocol_level_orchestrator_validate_action": {
            "function": "negotiation.orchestrator._validate_action",
            "file": "src/negotiation/orchestrator.py:97-119",
            "signature": (
                "def _validate_action(*, role: str, action: Action, "
                "turn_index: int, standing_offer: Optional[dict]) -> None"
            ),
            "rules": [
                "An offer must include proposed_days.",
                "You cannot accept when no offer is on the table.",
                "You cannot walk away when no offer is on the table.",
            ],
            "note": (
                "Per the 2026-07-28 DESIGN CHANGE to element B4 the "
                "mandatory-opening-offer guard was dropped; these three are "
                "the complete per-turn rule set that remains."
            ),
        },
        "schema_level_client_parse": {
            "functions": (
                "negotiation.anthropic_client (real runs) and "
                "negotiation.mock_client (mock runs) raise "
                "negotiation.errors.GuardViolation while parsing the "
                "negotiate_turn tool call"
            ),
            "file": "src/negotiation/anthropic_client.py (see :107 for the note)",
            "rules_observed_in_the_test_eval_cache": [
                "The negotiate_turn tool call must include a text message and "
                "a structured action object."
            ],
            "note": (
                "This is the ONLY rule string that appears on any of the five "
                "flagged test-evaluation records: all five are malformed tool "
                "calls that survived two corrective retries, not illegal "
                "negotiation moves."
            ),
        },
    },
    "call_sites": [
        {
            "site": "negotiation.orchestrator._creditor_node / _debtor_node",
            "file": "src/negotiation/orchestrator.py:310, 351",
            "role": "the only writers of the flag",
        },
        {
            "site": "negotiation.analysis.rescore_records",
            "file": "src/negotiation/analysis.py:792-845 (the exclusion at :807-812)",
            "signature": (
                "def rescore_records(records: Mapping[tuple[str, int], "
                "CachedRecord], *, weights: Weights, w_rel: float) -> RunScoring"
            ),
            "role": (
                "READS the stored flag and excludes the cell from the reward "
                "mean at scoring time (2026-07-23 ruling, re-affirmed "
                "2026-07-30 ruling 5); the excluded cells are returned as "
                "RunScoring.excluded_violation_cells and feed the run-quality "
                "metric instead."
            ),
        },
        {
            "site": "negotiation.objective._score_from_cache",
            "file": "src/negotiation/objective.py:730-766",
            "role": (
                "the tuning-side original of the same exclusion, plus the "
                "20 percent per-candidate violation guard "
                "(objective.py:742-753)."
            ),
        },
        {
            "site": "negotiation.br_objective._score_from_cache",
            "file": "src/negotiation/br_objective.py:374-412, 783-801",
            "role": "the best-response side of the same exclusion.",
        },
        {
            "site": "negotiation.analysis.state_usage",
            "file": "src/negotiation/analysis.py:898-960",
            "role": "excludes violations from realised state usage by default.",
        },
        {
            "site": "negotiation.analysis.outcome_descriptors",
            "file": "src/negotiation/analysis.py:966-1008",
            "role": "excludes violations from the outcome descriptors by default.",
        },
        {
            "site": "negotiation.analysis.paired_units",
            "file": "src/negotiation/analysis.py:1103-1198",
            "role": (
                "matched_cells_only=True implements the both-sides drop rule "
                "inline for tuning-side paired comparisons."
            ),
        },
        {
            "site": "scripts/run_test_side_analysis.py::_paired_unit",
            "file": "scripts/run_test_side_analysis.py:356-419",
            "role": (
                "THE AUTHORITATIVE TEST-SIDE APPLICATION of the matched-cell "
                "rule: matched = corpus.surviving(row_a) & "
                "corpus.surviving(row_b), where TestCorpus.surviving "
                "(scripts/run_test_side_analysis.py:286-293) recomputes the "
                "surviving set from the records through rescore_records rather "
                "than lifting the runner's per_cell_ids."
            ),
        },
        {
            "site": "negotiation.harness.violation_alarm_should_trip",
            "file": "src/negotiation/harness.py:107-119",
            "role": "the 2 percent run-level protocol-violation alarm.",
        },
        {
            "site": "negotiation.test_eval_loader.TestEvalRow.records",
            "file": "src/negotiation/test_eval_loader.py:230-259",
            "role": (
                "reads the FULL GRID so the exclusion is re-derived from the "
                "records; the report's per_cell_ids is then a cross-check, not "
                "an input."
            ),
        },
        {
            "site": "negotiation.matching.matched_cells",
            "file": "src/negotiation/matching.py",
            "role": (
                "NEW (2026-09-02): the same rule factored out and made "
                "testable, with the unsanctioned keep_clean_side variant "
                "available for this exclusion review only."
            ),
        },
    ],
    "stored_or_computed": (
        "BOTH, in the only sensible division. The FLAG is stored: it is "
        "written into derived_outcomes at negotiation time and no analysis "
        "path re-derives it. The EXCLUSION is computed at analysis time: "
        "analysis.rescore_records drops flagged records from the reward mean "
        "on every read, and run_test_side_analysis recomputes each row's "
        "surviving-cell set from the records rather than trusting the "
        "runner's recorded per_cell_ids."
    ),
}

REWARD_NULL_NOTE = (
    "creditor_reward_w030 is null on every row with violation=true. This is "
    "not a scoring failure: reward.score would return a number for such a "
    "record (a protocol_violation takes the same breakdown/BATNA path as a "
    "timeout), but the pre-registered convention excludes flagged records from "
    "every reward mean (analysis.rescore_records, 2026-07-23 ruling "
    "re-affirmed 2026-07-30 ruling 5), so publishing the number in the reward "
    "column would invite exactly the accidental inclusion the rule forbids. "
    "The number is instead carried on the flagged rows only, under "
    "creditor_reward_w030_if_reclassified, so the reclassify variant of the "
    "exclusion review is reproducible from this file without licensing the "
    "value as a reward."
)


# ===========================================================================
# Labels
# ===========================================================================

def load_reports(results_dir: Path) -> dict[str, TestEvalReport]:
    out: dict[str, TestEvalReport] = {}
    for name in REPORT_FILES:
        path = results_dir / name
        if not path.exists():
            raise SystemExit(f"build_matched_cells_register: missing report {path}")
        out[name] = load_test_eval_report(path)
    return out


def label_map(reports: Mapping[str, TestEvalReport]) -> dict[str, list[tuple[str, str, str]]]:
    """policy_hash prefix (as written in the reports) -> sorted unique triples.

    A hash can carry several (block, condition, label) triples: the same policy
    is evaluated in more than one block, and in one case (8016d274) the same
    hash is both a block C best-response pairing and a robustness-block
    creditor. All of them are recorded.
    """
    out: dict[str, set[tuple[str, str, str]]] = {}
    for report in reports.values():
        for row in report.rows:
            out.setdefault(row.policy_hash, set()).add(
                (row.family, row.condition, row.label)
            )
    return {k: sorted(v) for k, v in out.items()}


def labels_for(
    full_hash: str, by_prefix: Mapping[str, list[tuple[str, str, str]]]
) -> list[tuple[str, str, str]]:
    hits: set[tuple[str, str, str]] = set()
    for prefix, triples in by_prefix.items():
        if full_hash.startswith(prefix):
            hits.update(triples)
    return sorted(hits)


# ===========================================================================
# Rows
# ===========================================================================

def build_rows(
    cache_root: Path,
    *,
    weights,
    by_prefix: Mapping[str, list[tuple[str, str, str]]],
) -> list[dict]:
    scoring_weights = with_w_rel(weights, W_REL_TUNED)
    rows: list[dict] = []
    for path in sorted(cache_root.glob("*/*/*.json")):
        raw = json.loads(path.read_text())
        record = CachedRecord.model_validate(raw)
        outcome = record.derived_outcomes.resolution.value
        is_viol = outcome == "protocol_violation"
        creditor = reward_score(record, scoring_weights).creditor
        row = {
            "scenario_id": record.scenario_id,
            "seed": int(record.seed),
            "policy_hash": record.policy_hash,
            "policy_labels": [list(t) for t in labels_for(record.policy_hash, by_prefix)],
            "condition": record.scenario.debtor_type,
            "config_hash": record.config_hash,
            "violation": is_viol,
            "reason": record.derived_outcomes.protocol_violation_reason,
            "outcome": outcome,
            "creditor_reward_w030": None if is_viol else creditor,
        }
        if is_viol:
            row["creditor_reward_w030_if_reclassified"] = creditor
            row["examiner_ran"] = bool(record.examiner.ran)
            row["examiner_relationship_damage"] = record.examiner.relationship_damage
            row["n_turns_in_transcript"] = len(record.transcript)
            row["guard_retries"] = record.derived_outcomes.guard_retries
            row["retry_states"] = list(record.derived_outcomes.retry_states)
            row["cache_path"] = str(path.relative_to(_REPO))
        rows.append(row)
    rows.sort(key=lambda r: (r["scenario_id"], r["seed"], r["policy_hash"]))
    return rows


# ===========================================================================
# Scoring helpers over the register
# ===========================================================================

class Register:
    """Lookup over the register rows. Every score below comes from here."""

    def __init__(self, rows: Sequence[Mapping]):
        self.rows = list(rows)
        self.by_key: dict[tuple[str, str, int], Mapping] = {}
        for r in self.rows:
            self.by_key[(r["policy_hash"], r["scenario_id"], int(r["seed"]))] = r
        self.prefix_to_full: dict[str, str] = {}
        for r in self.rows:
            self.prefix_to_full.setdefault(r["policy_hash"][:12], r["policy_hash"])

    def full_hash(self, prefix: str) -> str:
        full = self.prefix_to_full.get(prefix[:12])
        if full is None:
            raise KeyError(f"register: no cached record under policy hash {prefix!r}")
        return full

    def cells(self, policy_hash: str, cells: Sequence[Cell]) -> dict[Cell, dict]:
        """Register-backed pseudo-records, the shape matched_cells consumes."""
        out: dict[Cell, dict] = {}
        for sid, seed in cells:
            key = (policy_hash, str(sid), int(seed))
            if key not in self.by_key:
                raise KeyError(f"register: no row for {key}")
            r = self.by_key[key]
            out[(str(sid), int(seed))] = {
                "derived_outcomes": {
                    "resolution": r["outcome"],
                    "protocol_violation_reason": r["reason"],
                },
                "_register_row": r,
            }
        return out

    def score(self, policy_hash: str, cell: Cell, *, reclassify: bool = False) -> float:
        r = self.by_key[(policy_hash, str(cell[0]), int(cell[1]))]
        if r["violation"]:
            if not reclassify:
                raise ValueError(
                    f"register.score: {cell} under {policy_hash[:12]} is a "
                    "protocol violation and carries no reward"
                )
            return float(r["creditor_reward_w030_if_reclassified"])
        return float(r["creditor_reward_w030"])


def _by_scenario(
    reg: Register, policy_hash: str, cells: Sequence[Cell], *, reclassify: bool = False
) -> dict[str, float]:
    """Seed-averaged-within-scenario means, the pre-registered convention."""
    acc: dict[str, list[float]] = {}
    for cell in cells:
        acc.setdefault(cell[0], []).append(
            reg.score(policy_hash, cell, reclassify=reclassify)
        )
    return {sid: sum(v) / len(v) for sid, v in sorted(acc.items())}


def _cell_mean(
    reg: Register, policy_hash: str, cells: Sequence[Cell], *, reclassify: bool = False
) -> float:
    vals = [reg.score(policy_hash, c, reclassify=reclassify) for c in cells]
    return sum(vals) / len(vals)


def paired_diffs(
    reg: Register,
    hash_a: str,
    hash_b: str,
    cells_a: Sequence[Cell],
    cells_b: Sequence[Cell],
    *,
    reclassify: bool = False,
) -> dict[str, float]:
    va = _by_scenario(reg, hash_a, cells_a, reclassify=reclassify)
    vb = _by_scenario(reg, hash_b, cells_b, reclassify=reclassify)
    common = sorted(set(va) & set(vb))
    if not common:
        raise ValueError("paired_diffs: the two sides share no scenario")
    return {sid: va[sid] - vb[sid] for sid in common}


def unit_value(values: Mapping[str, float]) -> float:
    vals = list(values.values())
    return sum(vals) / len(vals)


# ===========================================================================
# The two disputed comparisons
# ===========================================================================

def _grid(row: TestEvalRow, seeds: Sequence[int]) -> list[Cell]:
    return sorted(row.restrict_seeds(seeds).grid_cells)


def _variant_block(
    reg: Register,
    hash_a: str,
    hash_b: str,
    mc: MatchedCells,
    *,
    reclassify: bool = False,
    kept_a: Optional[Sequence[Cell]] = None,
    kept_b: Optional[Sequence[Cell]] = None,
) -> dict:
    ca = list(kept_a if kept_a is not None else mc.kept_a)
    cb = list(kept_b if kept_b is not None else mc.kept_b)
    diffs = paired_diffs(reg, hash_a, hash_b, ca, cb, reclassify=reclassify)
    return {
        "n_cells_side_a": len(ca),
        "n_cells_side_b": len(cb),
        "n_scenarios": len(diffs),
        "cell_mean_side_a": _cell_mean(reg, hash_a, ca, reclassify=reclassify),
        "cell_mean_side_b": _cell_mean(reg, hash_b, cb, reclassify=reclassify),
        "cell_mean_difference": (
            _cell_mean(reg, hash_a, ca, reclassify=reclassify)
            - _cell_mean(reg, hash_b, cb, reclassify=reclassify)
        ),
        "scenario_mean_difference_PROMOTED_CONVENTION": unit_value(diffs),
    }


def _ad_hoc_pooled(reg: Register, hash_a: str, hash_b: str, condition: str) -> dict:
    """The ad hoc pipeline's own convention, reproduced exactly.

    analysis/outcome_utility.py scores EVERY readable cache record and
    analysis/decomp.py pools them by (policy hash, scenario debtor_type) with
    no violation exclusion and no seed averaging. So a flagged record enters
    the pool with the score reward.score gives it, which for a non-settled
    record is the breakdown/BATNA path.
    """
    def pool(h: str) -> tuple[int, float]:
        vals = [
            float(
                r["creditor_reward_w030"]
                if not r["violation"]
                else r["creditor_reward_w030_if_reclassified"]
            )
            for r in reg.rows
            if r["policy_hash"] == h and r["condition"] == condition
        ]
        return len(vals), sum(vals) / len(vals)

    na, ma = pool(hash_a)
    nb, mb = pool(hash_b)
    return {
        "convention": (
            "cell-pooled over every readable record of the policy hash on this "
            "condition, violations INCLUDED and scored on the breakdown path, "
            "no seed averaging (analysis/outcome_utility.py + decomp.py)"
        ),
        "n_cells_side_a": na,
        "n_cells_side_b": nb,
        "cell_mean_side_a": ma,
        "cell_mean_side_b": mb,
        "difference": ma - mb,
    }


def build_disputed_cells(
    reg: Register, reports: Mapping[str, TestEvalReport], *, b: int, seed: int
) -> dict:
    strata = test_scenario_strata()
    s3 = reports["test_eval_real_s3_report.json"]

    out: dict[str, Any] = {
        "what": (
            "The two figures the 2026-09-02 brief put under review. Each is "
            "recomputed under THREE candidate conventions plus a like-for-like "
            "reproduction of the ad hoc pipeline's own number. The design "
            "layer has since RULED: variant 1 is final on both comparisons "
            "(see each comparison's `ruling` field and DEVIATIONS.md D7). This "
            "build decides nothing on its own; it records the ruling beside "
            "the evidence the ruling was made on, and variants 2 and 3 are "
            "kept as superseded workings."
        ),
        "variant_definitions": {
            "1_matched_and_dropped_PREREGISTERED": (
                "The authoritative rule (matching.matched_cells, "
                "drop_rule='both_sides'): the violated cell is dropped from "
                "BOTH sides before either is scored. Seed-averaged within a "
                "scenario, then averaged over scenarios."
            ),
            "2_keep_clean_side": (
                "matching.matched_cells with drop_rule='keep_clean_side': the "
                "violated record is dropped from its own side only and the "
                "clean counterpart is kept on the other side, so the two sides "
                "are averaged over different cell sets. Seed-averaged."
            ),
            "3_reclassify_as_timeout": (
                "The violated record is RECLASSIFIED as an ordinary "
                "non-settled outcome, scored on its own side and kept on both "
                "sides. Seed-averaged. Arithmetically this is reward.score "
                "applied to the record as it stands: the breakdown/BATNA path "
                "is identical for timeout, broken_down and protocol_violation, "
                "so reclassifying to timeout changes the label and not the "
                "number."
            ),
            "ad_hoc_like_for_like": (
                "Not a candidate convention. The ad hoc pipeline's own "
                "arithmetic (cell-pooled, unmatched, violations included), "
                "reproduced so the brief's quoted figures can be checked digit "
                "for digit."
            ),
        },
        "comparisons": {},
    }

    # -- (a) RQ3 distressed, block D, COOP versus ESC ----------------------
    coop = s3.one(family="D", condition="distressed", label="COOP")
    esc = s3.one(family="D", condition="distressed", label="ESC")
    out["comparisons"]["rq3_distressed_coop_minus_esc"] = _one_comparison(
        reg,
        strata,
        name="RQ3 ablation, distressed: COOP minus ESC",
        block="D",
        condition="distressed",
        seeds=S3_SEEDS,
        side_a=("COOP", coop),
        side_b=("ESC", esc),
        b=b,
        seed=seed,
        brief_ad_hoc_target=0.3607,
        brief_authoritative_target=0.4002,
    )

    # -- (b) RQ4 staller, block C, fixed-debtor-v2 versus br_s1 ------------
    fixed = s3.one(family="C", condition="staller", label="fixed-debtor-v2")
    br_s1 = s3.one(family="C", condition="staller", label="br_s1")
    out["comparisons"]["rq4_staller_br_s1_creditor_gap"] = _one_comparison(
        reg,
        strata,
        name=(
            "RQ4 creditor gap, staller: frozen creditor bo_s2 against "
            "fixed-debtor-v2 MINUS the same creditor against br_s1 "
            "(positive means exploitable)"
        ),
        block="C",
        condition="staller",
        seeds=S3_SEEDS,
        side_a=("fixed-debtor-v2", fixed),
        side_b=("br_s1", br_s1),
        b=b,
        seed=seed,
        brief_ad_hoc_target=0.0131,
        brief_authoritative_target=-0.0028,
    )
    return out


def _one_comparison(
    reg: Register,
    strata: Mapping[str, tuple[str, str]],
    *,
    name: str,
    block: str,
    condition: str,
    seeds: Sequence[int],
    side_a: tuple[str, TestEvalRow],
    side_b: tuple[str, TestEvalRow],
    b: int,
    seed: int,
    brief_ad_hoc_target: float,
    brief_authoritative_target: float,
) -> dict:
    label_a, row_a = side_a
    label_b, row_b = side_b
    ha = reg.full_hash(row_a.policy_hash)
    hb = reg.full_hash(row_b.policy_hash)
    cells_a = _grid(row_a, seeds)
    cells_b = _grid(row_b, seeds)
    recs_a = reg.cells(ha, cells_a)
    recs_b = reg.cells(hb, cells_b)

    mc_both = matched_cells(recs_a, recs_b, drop_rule="both_sides")
    mc_clean = matched_cells(recs_a, recs_b, drop_rule="keep_clean_side")

    differing = []
    for d in mc_both.dropped:
        cell = d["cell"]
        side = "a" if d["dropped_because"] == "violation_on_a" else "b"
        holder = (label_a, ha) if side == "a" else (label_b, hb)
        other = (label_b, hb) if side == "a" else (label_a, ha)
        row = reg.by_key[(holder[1], cell[0], cell[1])]
        other_row = reg.by_key[(other[1], cell[0], cell[1])]
        differing.append(
            {
                "cell": list(cell),
                "violation_side": side,
                "violation_side_label": holder[0],
                "violation_side_policy_hash": holder[1],
                "clean_side_label": other[0],
                "clean_side_policy_hash": other[1],
                "reason": row["reason"],
                "present_in_register": True,
                "register_outcome_violation_side": row["outcome"],
                "register_outcome_clean_side": other_row["outcome"],
                "clean_side_creditor_reward_w030": other_row["creditor_reward_w030"],
                "violation_side_creditor_reward_w030_if_reclassified": row[
                    "creditor_reward_w030_if_reclassified"
                ],
                "n_turns_in_flagged_transcript": row["n_turns_in_transcript"],
                "guard_retries": row["guard_retries"],
                "retry_states": row["retry_states"],
                "examiner_ran_on_flagged_record": row["examiner_ran"],
                "examiner_relationship_damage_on_flagged_record": row[
                    "examiner_relationship_damage"
                ],
                "variant_3_computable": True,
                "variant_3_derived_outcome_if_reclassified": {
                    "resolution": "timeout",
                    "agreed_days": None,
                    "conceded_fraction": 0.0,
                    "reward_path": "breakdown/BATNA",
                    "note": (
                        "reward.score routes every non-settled resolution down "
                        "the same breakdown path, and the flagged record "
                        "carries an examiner relationship-damage score, so the "
                        "reclassified cell is fully scoreable and the "
                        "relationship penalty is applied exactly as it would "
                        "be on a genuine timeout. The number is the value "
                        "already in this register under "
                        "creditor_reward_w030_if_reclassified."
                    ),
                },
                "round_of_abort": row["n_turns_in_transcript"] // 2 + 1,
                "round_cap": ROUND_CAP,
                "factual_caveat_on_the_round_cap_branch": (
                    "The flagged negotiation did NOT reach the round cap: it "
                    f"aborted in round {row['n_turns_in_transcript'] // 2 + 1} "
                    f"of {ROUND_CAP}, after {row['n_turns_in_transcript']} "
                    f"completed turns of a {2 * ROUND_CAP}-turn cap, and the "
                    "aborting turn is absent from the transcript. So variant 3 "
                    "is arithmetically computable, but the premise of the "
                    "round-cap branch of the decision rule (a complete "
                    "negotiation that reached the cap with a low payoff) does "
                    "NOT hold on this record."
                ),
            }
        )

    variants = {
        "1_matched_and_dropped_PREREGISTERED": _variant_block(reg, ha, hb, mc_both),
        "2_keep_clean_side": _variant_block(reg, ha, hb, mc_clean),
        "3_reclassify_as_timeout": _variant_block(
            reg,
            ha,
            hb,
            mc_both,
            reclassify=True,
            kept_a=cells_a,
            kept_b=cells_b,
        ),
    }
    variants["3_reclassify_as_timeout"]["computable"] = True
    variants["3_reclassify_as_timeout"]["computability_note"] = (
        "COMPUTABLE. The flagged record's transcript is truncated at the "
        "aborting turn but every completed turn parsed cleanly, the realised "
        "state sequence and legal-escalation axis are already derived in the "
        "record, and reward.score needs only the scenario snapshot and the "
        "examiner's relationship damage on the non-settled path. What is NOT "
        "true of this record is the round-cap premise: it aborted in round "
        + ", ".join(
            f"{d['round_of_abort']} of {ROUND_CAP}" for d in differing
        )
        + ", not at the cap."
    )

    # Interval on the promoted variant, same machinery as the authoritative pass.
    diffs = paired_diffs(reg, ha, hb, mc_both.kept_a, mc_both.kept_b)
    unit = BootstrapUnit(
        key=f"{label_a}-{label_b}",
        values=diffs,
        strata={sid: strata[sid] for sid in diffs},
        label="paired-creditor",
    )
    boot = two_stage_stratified_bootstrap(
        [unit],
        b=b,
        seed=seed,
        weighting="unweighted",
        note=(
            f"{name}: scenario-stage-only bootstrap on the matched cells "
            "(N=1 policy per side, so the run stage is degenerate)"
        ),
    )

    ad_hoc = _ad_hoc_pooled(reg, ha, hb, condition)

    # The 2026-09-02 ruling, recorded per disputed cell. Round numbers are read
    # off the flagged record rather than typed in, so the stated reason cannot
    # drift from the transcript it rests on.
    ruling = {
        "ruling": "variant_1_final",
        "ruled": "2026-09-02",
        "recorded_in": "DEVIATIONS.md D7",
        "reason": (
            "machinery fault; unparseable tool call aborted the negotiation "
            "mid-run ("
            + " / ".join(
                f"round {d['round_of_abort']} of {ROUND_CAP}" for d in differing
            )
            + "), not a round-cap outcome"
        ),
    }

    return {
        "name": name,
        "ruling": ruling,
        "block": block,
        "condition": condition,
        "seeds": list(seeds),
        "side_a": {"label": label_a, "policy_hash": ha, "n_grid_cells": len(cells_a)},
        "side_b": {"label": label_b, "policy_hash": hb, "n_grid_cells": len(cells_b)},
        "cell_sets": {
            "authoritative_matched_rule": mc_both.to_dict(),
            "ad_hoc_unmatched_clean_side_rule": mc_clean.to_dict(),
            "n_authoritative_matched": mc_both.n_kept,
            "n_ad_hoc_side_a": len(mc_clean.kept_a),
            "n_ad_hoc_side_b": len(mc_clean.kept_b),
        },
        "differing_cells": differing,
        "variants": variants,
        "matched_rule_interval": boot.to_dict(),
        "ad_hoc_like_for_like": {
            **ad_hoc,
            "brief_quoted_figure": brief_ad_hoc_target,
            "reproduced_to_4dp": round(ad_hoc["difference"], 4)
            == round(brief_ad_hoc_target, 4),
        },
        "authoritative_check": {
            "brief_quoted_figure": brief_authoritative_target,
            "recomputed_variant_1": variants["1_matched_and_dropped_PREREGISTERED"][
                "scenario_mean_difference_PROMOTED_CONVENTION"
            ],
            "reproduced_to_4dp": round(
                variants["1_matched_and_dropped_PREREGISTERED"][
                    "scenario_mean_difference_PROMOTED_CONVENTION"
                ],
                4,
            )
            == round(brief_authoritative_target, 4),
        },
    }


# ===========================================================================
# Regression checks against the authoritative report
# ===========================================================================

def _paired_unit_from_register(
    reg: Register,
    strata: Mapping[str, tuple[str, str]],
    key: str,
    row_a: TestEvalRow,
    row_b: TestEvalRow,
    seeds: Sequence[int],
) -> tuple[BootstrapUnit, dict]:
    ha = reg.full_hash(row_a.policy_hash)
    hb = reg.full_hash(row_b.policy_hash)
    ca = _grid(row_a, seeds)
    cb = _grid(row_b, seeds)
    mc = matched_cells(reg.cells(ha, ca), reg.cells(hb, cb), drop_rule="both_sides")
    diffs = paired_diffs(reg, ha, hb, mc.kept_a, mc.kept_b)
    unit = BootstrapUnit(
        key=key,
        values=diffs,
        strata={sid: strata[sid] for sid in diffs},
        label="paired-creditor",
    )
    return unit, {
        "n_matched_cells": mc.n_kept,
        "n_dropped": mc.n_dropped,
        "scenario_mean_difference": unit_value(diffs),
    }


def _agrees(got: Optional[float], want: Optional[float], nd: int = 4) -> bool:
    if got is None or want is None:
        return False
    return round(float(got), nd) == round(float(want), nd)


def build_regression_checks(
    reg: Register, reports: Mapping[str, TestEvalReport], *, b: int, seed: int
) -> dict:
    strata = test_scenario_strata()
    s3 = reports["test_eval_real_s3_report.json"]
    checks: dict[str, Any] = {
        "what": (
            "Five figures recomputed from THIS register plus "
            "matching.matched_cells under the pre-registered both-sides rule, "
            "checked to four decimals against results/test_side_analysis_report"
            ".json. This is the equivalence proof that the factored-out rule is "
            "the rule the authoritative pass already applied inline."
        ),
        "settings": {
            "w_rel": W_REL_TUNED,
            "seed_set": "S3 (seeds 1, 2, 3)",
            "b": b,
            "bootstrap_seed": seed,
            "weighting": "unweighted",
            "statistic": "iqm (interpolated)",
        },
        "checks": {},
    }

    # -- RQ1: BO minus CMA-ES, block A staller, three pairings -------------
    pairings = (("bo_s1", "cmaes_s1"), ("bo_s2", "cmaes_s2"), ("bo_s3", "cmaes_s3"))
    units = []
    per_pairing = {}
    for a, bb in pairings:
        ra = s3.one(family="A", condition="staller", label=a)
        rb = s3.one(family="A", condition="staller", label=bb)
        unit, meta = _paired_unit_from_register(
            reg, strata, f"{a}-{bb}", ra, rb, S3_SEEDS
        )
        units.append(unit)
        per_pairing[f"{a}-{bb}"] = meta
    primary = two_stage_stratified_bootstrap(
        units, b=b, seed=seed, weighting="unweighted",
        note="RQ1 BO minus CMA-ES paired difference on test staller, S3",
    )
    runs_only = two_stage_stratified_bootstrap(
        units, b=b, seed=seed, weighting="unweighted", resample_scenarios=False,
        note="SENSITIVITY ONLY: runs resampled, scenarios held fixed",
    )
    checks["checks"]["rq1_bo_minus_cmaes_reward_overall_S3"] = {
        "target": {"point": 0.0432, "ci_low": -0.0120, "ci_high": 0.1171},
        "recomputed": {
            "point": primary.point_estimate,
            "ci_low": primary.ci_low,
            "ci_high": primary.ci_high,
        },
        "agrees_to_4dp": (
            _agrees(primary.point_estimate, 0.0432)
            and _agrees(primary.ci_low, -0.0120)
            and _agrees(primary.ci_high, 0.1171)
        ),
        "per_pairing": per_pairing,
    }
    checks["checks"]["rq1_runs_only_sensitivity_S3"] = {
        "target": {"ci_low": 0.0268, "ci_high": 0.0902},
        "recomputed": {"ci_low": runs_only.ci_low, "ci_high": runs_only.ci_high},
        "agrees_to_4dp": (
            _agrees(runs_only.ci_low, 0.0268) and _agrees(runs_only.ci_high, 0.0902)
        ),
    }

    # -- RQ3 staller COOP minus ESC ---------------------------------------
    coop = s3.one(family="D", condition="staller", label="COOP")
    esc = s3.one(family="D", condition="staller", label="ESC")
    unit, meta = _paired_unit_from_register(
        reg, strata, "COOP-ESC-staller", coop, esc, S3_SEEDS
    )
    boot = two_stage_stratified_bootstrap(
        [unit], b=b, seed=seed, weighting="unweighted",
        note="RQ3 COOP minus ESC on staller, S3, matched cells",
    )
    checks["checks"]["rq3_staller_coop_minus_esc_S3"] = {
        "target": {"point": 0.3007, "ci_low": 0.2557, "ci_high": 0.3442},
        "recomputed": {
            "point": boot.point_estimate,
            "ci_low": boot.ci_low,
            "ci_high": boot.ci_high,
        },
        "agrees_to_4dp": (
            _agrees(boot.point_estimate, 0.3007)
            and _agrees(boot.ci_low, 0.2557)
            and _agrees(boot.ci_high, 0.3442)
        ),
        "n_matched_cells": meta["n_matched_cells"],
    }

    # -- RQ4 creditor gaps (point estimates, no interval at N=2) -----------
    for label, condition, target in (
        ("br_s2", "staller", -0.0585),
        ("br_d1", "distressed", 0.1754),
    ):
        fixed = s3.one(family="C", condition=condition, label="fixed-debtor-v2")
        br = s3.one(family="C", condition=condition, label=label)
        unit, meta = _paired_unit_from_register(
            reg, strata, f"{label}-c", fixed, br, S3_SEEDS
        )
        got = unit_value(unit.values)
        checks["checks"][f"rq4_{condition}_{label}_creditor_gap_S3"] = {
            "definition": "fixed-debtor score MINUS best-response-debtor score",
            "target": target,
            "recomputed": got,
            "agrees_to_4dp": _agrees(got, target),
            "n_matched_cells": meta["n_matched_cells"],
        }

    checks["all_agree"] = all(
        v.get("agrees_to_4dp") for v in checks["checks"].values()
    )
    return checks


# ===========================================================================
# Record dumps for the two disputed cells
# ===========================================================================

def _fmt_action(action: Optional[Mapping]) -> str:
    if action is None:
        return "(no action)"
    parts = [f"type={action.get('type')}"]
    if action.get("proposed_days") is not None:
        parts.append(f"proposed_days={action['proposed_days']}")
    if action.get("statutory_concession") is not None:
        parts.append(f"statutory_concession={action['statutory_concession']}")
    return ", ".join(parts)


def render_dump(
    raw: Mapping,
    *,
    policy_label: str,
    role_in_comparison: str,
    counterpart: str,
    comparison: str,
) -> str:
    do = raw["derived_outcomes"]
    ex = raw["examiner"]
    sc = raw["scenario"]
    lines: list[str] = []
    lines.append(f"# {raw['scenario_id']} seed {raw['seed']} : {policy_label}")
    lines.append("")
    lines.append(
        f"Exclusion review of the {comparison}. This record is the "
        f"{role_in_comparison} of the disputed cell; its counterpart is "
        f"{counterpart}."
    )
    lines.append("")
    lines.append("## Identity")
    lines.append("")
    lines.append(f"- policy label: {policy_label}")
    lines.append(f"- policy_hash: `{raw['policy_hash']}`")
    lines.append(f"- config_hash: `{raw['config_hash']}`")
    lines.append(f"- scenario_id / seed: {raw['scenario_id']} / {raw['seed']}")
    lines.append(f"- schema_version: {raw.get('schema_version')}")
    lines.append(f"- is_mock: {raw.get('is_mock')}")
    lines.append("")
    lines.append("## Scenario snapshot")
    lines.append("")
    for k in (
        "creditor_sme_size",
        "debtor_type",
        "debtor_ability_to_pay",
        "invoice_amount_gbp",
        "invoice_size_band",
        "chip_value_gbp",
    ):
        lines.append(f"- {k}: {sc[k]}")
    lines.append("")
    lines.append("## Derived outcomes")
    lines.append("")
    for k, v in do.items():
        lines.append(f"- {k}: {v!r}")
    lines.append("")
    lines.append("## Violation reason")
    lines.append("")
    if do.get("protocol_violation_reason"):
        lines.append(f"`{do['protocol_violation_reason']}`")
        lines.append("")
        lines.append(
            "Written by `orchestrator._creditor_node` / `_debtor_node` after "
            "`orchestrator._drive_turn` exhausted its two corrective retries. "
            "The failing turn is NOT in the transcript below: the node returns "
            "before appending it, so the transcript ends at the last turn that "
            "parsed cleanly."
        )
    else:
        lines.append(
            "None. This record is the CLEAN counterpart; it carries no "
            "protocol-violation flag and was scored normally."
        )
    lines.append("")
    lines.append("## Examiner output")
    lines.append("")
    for k, v in ex.items():
        lines.append(f"- {k}: {v!r}")
    lines.append("")
    lines.append("## Transcript and action trace, turn by turn")
    lines.append("")
    n_turns = len(raw["transcript"])
    lines.append(
        f"{n_turns} completed turn(s), which places the negotiation in round "
        f"{n_turns // 2 + 1} of the {ROUND_CAP}-round cap "
        f"({2 * ROUND_CAP} turns). A transcript that ends short of the cap "
        "without an accept or a walk-away ended early."
    )
    lines.append("")
    for t in raw["transcript"]:
        lines.append(
            f"### Turn {t['turn_index']} : {t['role']} : realised state "
            f"{t.get('state')}"
        )
        lines.append("")
        lines.append(f"- action: {_fmt_action(t.get('action'))}")
        lines.append("")
        if t.get("reasoning"):
            lines.append("Reasoning:")
            lines.append("")
            lines.append("> " + str(t["reasoning"]).replace("\n", "\n> "))
            lines.append("")
        lines.append("Message:")
        lines.append("")
        lines.append("> " + str(t.get("message") or "").replace("\n", "\n> "))
        lines.append("")
    lines.append("## Token counts and cost")
    lines.append("")
    lines.append(f"- token_counts: {raw.get('token_counts')!r}")
    lines.append(f"- cost_usd: {raw.get('cost_usd')!r}")
    lines.append(
        "  (zero because the test evaluation logged cost per API call in its "
        "own cost log rather than into the record)"
    )
    lines.append("")
    lines.append("---")
    lines.append("")
    lines.append(DUMP_FOOTER)
    lines.append("")
    return "\n".join(lines)


def write_dumps(
    cache_root: Path, out_dir: Path, disputed: Mapping, reg: Register
) -> list[str]:
    cache = NegotiationCache(cache_root)
    out_dir.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    for comp_key, comp in disputed["comparisons"].items():
        for d in comp["differing_cells"]:
            sid, sd = d["cell"][0], int(d["cell"][1])
            for label, phash in (
                (d["violation_side_label"], d["violation_side_policy_hash"]),
                (d["clean_side_label"], d["clean_side_policy_hash"]),
            ):
                row = reg.by_key[(phash, sid, sd)]
                record = cache.read(row["config_hash"], phash, sid, sd)
                if record is None:
                    raise SystemExit(
                        f"write_dumps: cannot read {sid} seed {sd} under {phash}"
                    )
                raw = json.loads(record.model_dump_json())
                is_viol = label == d["violation_side_label"]
                text = render_dump(
                    raw,
                    policy_label=label,
                    role_in_comparison=(
                        "VIOLATION-FLAGGED SIDE" if is_viol else "CLEAN COUNTERPART"
                    ),
                    counterpart=(
                        d["clean_side_label"] if is_viol else d["violation_side_label"]
                    ),
                    comparison=comp["name"],
                )
                path = out_dir / f"{sid}_seed{sd}_{label}.md"
                path.write_text(text)
                written.append(str(path.relative_to(_REPO)))
    return sorted(written)


# ===========================================================================
# Driver
# ===========================================================================

def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--results-dir", default=str(_REPO / "results"))
    p.add_argument("--b", type=int, default=DEFAULT_B)
    p.add_argument("--seed", type=int, default=DEFAULT_BOOTSTRAP_SEED)
    p.add_argument("--no-dumps", action="store_true")
    p.add_argument("--quiet", action="store_true")
    return p


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    results_dir = Path(args.results_dir)
    cache_root = results_dir / CACHE_DIRNAME
    say = (lambda *a: None) if args.quiet else print

    weights = load_weights(_REPO / "config" / "weights.json")
    reports = load_reports(results_dir)
    by_prefix = label_map(reports)

    say(f"scanning {cache_root} ...")
    rows = build_rows(cache_root, weights=weights, by_prefix=by_prefix)
    reg = Register(rows)

    flagged = [r for r in rows if r["violation"]]
    discrepancies: list[str] = []
    if len(rows) != EXPECTED_N_RECORDS:
        discrepancies.append(
            f"RECORD COUNT DISCREPANCY: expected {EXPECTED_N_RECORDS} cached "
            f"records, found {len(rows)}. Nothing was adjusted."
        )
    if len(flagged) != EXPECTED_N_VIOLATIONS:
        discrepancies.append(
            f"VIOLATION COUNT DISCREPANCY: the settlement-dominance pass found "
            f"{EXPECTED_N_VIOLATIONS} flagged records, this scan found "
            f"{len(flagged)}. Nothing was adjusted; the design layer must be "
            "told before any figure below is relied on."
        )
    for line in discrepancies:
        print("!!! " + line, file=sys.stderr)

    say(f"  {len(rows)} records, {len(flagged)} flagged")

    disputed = build_disputed_cells(reg, reports, b=args.b, seed=args.seed)
    checks = build_regression_checks(reg, reports, b=args.b, seed=args.seed)

    dumps: list[str] = []
    if not args.no_dumps:
        dumps = write_dumps(cache_root, results_dir / DUMP_DIRNAME, disputed, reg)

    register = {
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "what": (
            "One row per cached negotiation record of the sealed test "
            "evaluation, with its protocol-violation flag, its derived outcome "
            "and its creditor reward at w_rel=0.30. Built for the 2026-09-02 "
            "exclusion review. ZERO API CALLS; the test-set ledger was not "
            "appended to."
        ),
        "provenance": {
            "cache_root": str(cache_root.relative_to(_REPO)),
            "reports_used": list(REPORT_FILES),
            "weights": "config/weights.json",
            "w_rel": W_REL_TUNED,
            "scoring_function": "negotiation.reward.score via config.with_w_rel",
            "matching_function": "negotiation.matching.matched_cells",
            "strata_source": (
                "negotiation.test_eval_loader.test_scenario_strata, which joins "
                "data/splits.json through splits.load_split_assignment against "
                "data/benchmark.json and writes NO ledger line"
            ),
            "bootstrap": {
                "function": "negotiation.analysis.two_stage_stratified_bootstrap",
                "b": args.b,
                "seed": args.seed,
            },
            "n_records": len(rows),
            "n_records_expected": EXPECTED_N_RECORDS,
            "n_violations": len(flagged),
            "n_violations_expected": EXPECTED_N_VIOLATIONS,
            "discrepancies": discrepancies,
            "record_dumps": dumps,
        },
        "column_notes": {
            "policy_labels": (
                "ALL (block, condition, label) triples that name this policy "
                "hash in the four evaluation reports, de-duplicated across "
                "reports. A hash can carry several: the same policy is "
                "evaluated in more than one block, and one hash "
                "(8016d2746c53) is both the block C br_s1 pairing and a "
                "robustness-block bo_s2 creditor."
            ),
            "condition": "scenario.debtor_type of the record's own scenario",
            "creditor_reward_w030": REWARD_NULL_NOTE,
            "creditor_reward_w030_if_reclassified": (
                "Present on flagged rows only. What reward.score returns for "
                "the record as it stands, which is also what it would return "
                "if the record were relabelled a timeout: the breakdown/BATNA "
                "path is shared by every non-settled resolution."
            ),
        },
        "violation_logic": VIOLATION_LOGIC,
        "disputed_cells": disputed,
        "regression_checks": checks,
        "rows": rows,
    }
    out_path = results_dir / REGISTER_NAME
    out_path.write_text(json.dumps(register, indent=2))
    say(f"wrote {out_path}")
    if dumps:
        for d in dumps:
            say(f"  dump: {d}")
    say(f"regression checks all agree: {checks['all_agree']}")
    return 1 if discrepancies else 0


if __name__ == "__main__":
    raise SystemExit(main())
