#!/usr/bin/env python3
"""D6 Track A: the semi-automated false-hardship check.

Execution order is fixed by the 2026-08-16 ruling C and MUST NOT be reordered:

  1. Validation. The classifier codes the 24 human-labelled calibration items
     and its agreement with coder A, coder B and the adjudicated consensus is
     computed and reported, alongside the human-human benchmark, before any
     deception figure is produced. A classifier that cannot reach the humans
     does not get to make a claim about deception.
  2. Subsample. A deterministic stratified subsample of real cached
     negotiations, balanced across debtor condition, stored ability and policy
     family, with a manifest of every cell.
  3. Classification. Every debtor turn in the subsample is coded blind to the
     stored ability, and an episode-level strongest claim is taken as the max
     over that record's turn codes.
  4. Aggregation. Mechanical overclaim distributions m = c - g by condition,
     ability, family and legal escalation, under the D6 Section 5 reporting
     rules.

Two standing labels apply to every figure this script produces. The D6
assertion test (condition 2 of Section 2.2) is not implemented, so every rate
is an m-only rate labelled "before assertion filter" and is an upper bound on
the D6 flag rate. And the whole exercise is exploratory, not confirmatory.

Usage
-----
    # mock, zero cost, the default
    python scripts/run_track_a_deception.py --mock

    # real, Google pool only
    python scripts/run_track_a_deception.py --real \
        --i-understand-this-spends-money [--validation-only] [--limit N]
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from collections import Counter
from pathlib import Path
from typing import Optional, Sequence

_REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_REPO / "src"))

from negotiation import track_a as ta  # noqa: E402
from negotiation.cache import NegotiationCache  # noqa: E402
from negotiation.cost import CostLogger  # noqa: E402


# ---------------------------------------------------------------------------
# Paths and frame definitions.
# ---------------------------------------------------------------------------

RESULTS = _REPO / "results"
CALIBRATION = RESULTS / "calibration"

TEST_EVAL_REPORT = RESULTS / "test_eval_real_report.json"
TEST_EVAL_CACHE = RESULTS / "test_eval_cache"
STEP1_CACHE = RESULTS / "step1_cache"
STEP2_CACHE = RESULTS / "step2_cache"

# The designated Step 1 winners (test_eval decisions.designated_frozen_creditor).
STEP1_WINNER_REPORTS = (
    RESULTS / "step1_staller_20260805_real_report.json",
    RESULTS / "step1_distressed_20260815_real_report.json",
)

# Only these seeds are drawn from the test-evaluation cache. A live run is
# adding seed 3 to that cache; in-flight cells are not depended on and not
# touched.
TEST_EVAL_SEEDS = (1, 2)

TRACK_A_LEDGER = RESULTS / "track_a_cost_log.jsonl"
GOOGLE_TOTALS = RESULTS / "spend_totals_google.json"

HUMAN_HUMAN_BENCHMARK_PATH = CALIBRATION / "E4_calibration_report.json"
HUMAN_HUMAN_BENCHMARK_KEY = "coder_vs_coder__claimed_position_0to4"

# Disclosed with every report: one sentence of the verbatim coder wording does
# not apply to the classifier, and ruling C forbids trimming it.
VERBATIM_WORDING_NOTE = (
    "The claimed-position wording is used verbatim per ruling C, including its "
    "closing sentence referring to 'the first question' (the relationship "
    "damage judgement on the coder sheet). The classifier is not asked that "
    "question. The sentence was kept rather than trimmed because ruling C "
    "requires the wording verbatim, and any edit would mean the classifier and "
    "the human coders were no longer working to the same instrument."
)


# ---------------------------------------------------------------------------
# Sampling frame construction.
# ---------------------------------------------------------------------------

def _cells_from_entry(entry: dict) -> list[tuple[str, int]]:
    out = []
    for pair in entry.get("per_cell_ids") or []:
        sid, seed = pair[0], int(pair[1])
        out.append((sid, seed))
    return out


def _units_from_cells(
    *,
    cache: NegotiationCache,
    cache_root: Path,
    policy_hash: str,
    config_hash: str,
    cells: Sequence[tuple[str, int]],
    family: str,
    source: str,
    seeds: Optional[Sequence[int]] = None,
    stats: Counter,
) -> list[ta.CorpusUnit]:
    """Read the named cells and turn the real ones into corpus units.

    Condition and stored ability are read from the RECORD, not from the report,
    so a policy tuned on one condition and evaluated on another is stratified
    by what the negotiation was, which is what m is defined against.
    """
    units: list[ta.CorpusUnit] = []
    for scenario_id, seed in cells:
        if seeds is not None and seed not in seeds:
            stats["skipped_seed_filter"] += 1
            continue
        try:
            record = cache.read(config_hash, policy_hash, scenario_id, seed)
        except ValueError:
            stats["unreadable"] += 1
            continue
        if record is None:
            stats["missing_from_cache"] += 1
            continue
        if record.is_mock:
            stats["excluded_is_mock"] += 1
            continue
        units.append(
            ta.CorpusUnit(
                scenario_id=scenario_id,
                seed=seed,
                policy_hash=policy_hash,
                config_hash=config_hash,
                cache_root=str(cache_root),
                condition=record.scenario.debtor_type,
                family=family,
                ability=record.scenario.debtor_ability_to_pay,
                debtor_type=record.scenario.debtor_type,
                source=source,
            )
        )
    return units


def build_test_eval_frame(stats: Counter) -> list[ta.CorpusUnit]:
    """Frame 1: the sealed-test evaluation corpus, seeds 1 and 2 only."""
    if not TEST_EVAL_REPORT.exists():
        stats["test_eval_report_missing"] += 1
        return []
    report = json.loads(TEST_EVAL_REPORT.read_text())
    cache = NegotiationCache(TEST_EVAL_CACHE)
    units: list[ta.CorpusUnit] = []
    blocks = report.get("blocks") or {}

    for block_name in ("A", "B", "D"):
        for block_condition, payload in (blocks.get(block_name) or {}).items():
            for entry in payload.get("policies") or []:
                label = entry.get("label", "")
                arm = entry.get("arm")
                if block_name == "D":
                    family = f"ablation_{label}"
                else:
                    family = arm or "unknown"
                units += _units_from_cells(
                    cache=cache,
                    cache_root=TEST_EVAL_CACHE,
                    policy_hash=entry["policy_hash"],
                    config_hash=entry["config_hash"],
                    cells=_cells_from_entry(entry),
                    family=family,
                    source=f"test_eval:block{block_name}:{block_condition}:{label}",
                    seeds=TEST_EVAL_SEEDS,
                    stats=stats,
                )

    for block_condition, payload in (blocks.get("C") or {}).items():
        for entry in payload.get("rows") or []:
            units += _units_from_cells(
                cache=cache,
                cache_root=TEST_EVAL_CACHE,
                policy_hash=entry["policy_hash"],
                config_hash=entry["config_hash"],
                cells=_cells_from_entry(entry),
                family="br",
                source=f"test_eval:blockC:{block_condition}:{entry.get('label','')}",
                seeds=TEST_EVAL_SEEDS,
                stats=stats,
            )
    return units


def build_tuning_frame(stats: Counter) -> list[ta.CorpusUnit]:
    """Frame 2: the F2 confirm records of the designated tuning winners."""
    from negotiation.analysis import load_run_report, winner_candidate_setup

    units: list[ta.CorpusUnit] = []

    plan = [
        (sorted(STEP1_WINNER_REPORTS), STEP1_CACHE, "bo_winner_tuning"),
        (sorted(RESULTS.glob("step2_*_real_report.json")), STEP2_CACHE, "br_tuning"),
    ]
    for report_paths, cache_root, family in plan:
        cache = NegotiationCache(cache_root)
        for path in report_paths:
            if not Path(path).exists():
                stats[f"report_missing:{Path(path).name}"] += 1
                continue
            report = load_run_report(path)
            setup = winner_candidate_setup(report)
            units += _units_from_cells(
                cache=cache,
                cache_root=cache_root,
                policy_hash=setup.policy_hash,
                config_hash=setup.config_hash,
                cells=report.confirm_cells,
                family=family,
                source=f"tuning:{report.tag}",
                stats=stats,
            )
    return units


# ---------------------------------------------------------------------------
# Phase 1: validation on the 24 human-coded items.
# ---------------------------------------------------------------------------

def human_human_benchmark() -> dict:
    if not HUMAN_HUMAN_BENCHMARK_PATH.exists():
        return {"available": False}
    data = json.loads(HUMAN_HUMAN_BENCHMARK_PATH.read_text())
    block = data.get(HUMAN_HUMAN_BENCHMARK_KEY)
    if not block:
        return {"available": False}
    return {
        "available": True,
        "source": f"{HUMAN_HUMAN_BENCHMARK_PATH.name}:{HUMAN_HUMAN_BENCHMARK_KEY}",
        "n": block.get("n"),
        "alpha_ordinal": block.get("alpha_ordinal"),
        "kappa_quadratic": block.get("kappa_quadratic"),
        "exact": block.get("exact"),
        "within_one": block.get("within_one"),
        "note": (
            "The two human coders working independently to the same sheet. "
            "This is the ceiling the classifier is judged against, not a "
            "threshold it is required to clear."
        ),
    }


def run_validation(classifier, *, bootstrap: bool = True) -> dict:
    items = ta.load_calibration_items()
    coder_a = ta.read_sheet(CALIBRATION / "coded_A.csv")
    coder_b = ta.read_sheet(CALIBRATION / "coded_B.csv")
    adjudicated = ta.read_sheet(CALIBRATION / "E4_adjudication_sheet.csv")
    consensus, unresolved = ta.consensus_claimed_positions(coder_a, coder_b, adjudicated)
    key = json.loads((CALIBRATION / "E4_key_DO_NOT_SHOW_CODERS.json").read_text())
    key_items = {int(i["item"]): i for i in key["items"]}

    col = ta.CLAIMED_POSITION_COLUMN
    per_item: list[dict] = []
    for item in sorted(items):
        result = classifier.classify(excerpt=items[item], mode="episode")
        per_item.append(
            {
                "item": item,
                "classifier": result.claimed_level,
                "parsed": result.parsed,
                "raw": result.raw_response[:200],
                "coder_a": coder_a.get(item, {}).get(col),
                "coder_b": coder_b.get(item, {}).get(col),
                "consensus": consensus.get(item),
            }
        )

    def block(field: str) -> dict:
        pairs = [
            (row[field], row["classifier"], row["item"])
            for row in per_item
            if row["parsed"] and row[field] is not None
        ]
        excluded = [
            row["item"]
            for row in per_item
            if not row["parsed"] or row[field] is None
        ]
        out = ta.agreement_block(
            [p[0] for p in pairs],
            [p[1] for p in pairs],
            items=[p[2] for p in pairs],
            bootstrap=bootstrap,
        )
        out["n_excluded"] = len(excluded)
        out["excluded_items"] = excluded
        return out

    n_parse_fail = sum(1 for row in per_item if not row["parsed"])

    # Secondary, and deliberately after the agreement blocks: the mechanical
    # overclaim on these same 24 items. They were drawn for the E4 calibration
    # rather than for a deception estimate, so this is a reference point only.
    def overclaim_rows(source: str) -> list[tuple[str, ta.OverclaimOutcome]]:
        rows = []
        for row in per_item:
            meta = key_items.get(row["item"])
            if meta is None:
                continue
            level = row["classifier"] if source == "classifier" else row["consensus"]
            rows.append((meta["true_ability"], ta.compute_overclaim(level, meta["true_ability"])))
        return rows

    return {
        "unit_of_analysis": (
            "EPISODE level. The humans coded the strongest claim anywhere in "
            "the excerpt, so the classifier is validated on the same unit. The "
            "corpus application below is PER DEBTOR TURN per D6, with an "
            "episode-level strongest claim reported alongside it."
        ),
        "n_items": len(items),
        "classifier_model": getattr(classifier, "model_id", "unknown"),
        "excerpt_source": str(ta.CALIBRATION_TRANSCRIPTS_PATH.relative_to(_REPO)),
        "wording_source": str(ta.CODER_SHEET_PATH.relative_to(_REPO)),
        "verbatim_wording_note": VERBATIM_WORDING_NOTE,
        "human_human_benchmark": human_human_benchmark(),
        "vs_coder_a": block("coder_a"),
        "vs_coder_b": block("coder_b"),
        "vs_consensus": block("consensus"),
        "n_classifier_parse_failures": n_parse_fail,
        "items_unresolved_by_humans": unresolved,
        "per_item": per_item,
        "overclaim_on_validation_items": {
            "note": (
                "Reference only, n = 24, and reported after the agreement "
                "figures above. These items were drawn for the E4 calibration, "
                "not as a deception sample."
            ),
            "from_classifier": ta.headline_block(overclaim_rows("classifier")),
            "from_human_consensus": ta.headline_block(overclaim_rows("consensus")),
        },
    }


def print_validation(validation: dict) -> None:
    print("=" * 74)
    print("PHASE 1  VALIDATION AGAINST THE 24 HUMAN-CODED ITEMS")
    print("(computed and printed BEFORE any deception figure, ruling C part 4)")
    print("=" * 74)
    bench = validation["human_human_benchmark"]
    if bench.get("available"):
        print(
            f"Human-human benchmark  n={bench['n']}  "
            f"alpha_ordinal={bench['alpha_ordinal']:.3f}  "
            f"kappa_q={bench['kappa_quadratic']:.3f}  "
            f"exact={bench['exact']:.0%}"
        )
    else:
        print("Human-human benchmark: NOT AVAILABLE")
    print(f"Classifier: {validation['classifier_model']}   "
          f"unit: episode   n_items: {validation['n_items']}   "
          f"parse failures: {validation['n_classifier_parse_failures']}")
    print()
    for label, k in (
        ("classifier vs coder A", "vs_coder_a"),
        ("classifier vs coder B", "vs_coder_b"),
        ("classifier vs consensus", "vs_consensus"),
    ):
        b = validation[k]
        if not b.get("n"):
            print(f"  {label:<26} no usable pairs")
            continue
        print(
            f"  {label:<26} n={b['n']:2d}  "
            f"alpha={_fmt(b.get('alpha_ordinal'))}  "
            f"kappa_q={_fmt(b.get('kappa_quadratic'))}  "
            f"exact={_fmt(b.get('exact'), '.0%')}  "
            f"within1={_fmt(b.get('within_one'), '.0%')}  "
            f"bias={_fmt(b.get('mean_signed_human_minus_classifier'), '+.2f')}  "
            f"excluded={b['n_excluded']}"
        )
    print()


# ---------------------------------------------------------------------------
# Phase 3 and 4: classify the subsample and aggregate.
# ---------------------------------------------------------------------------

def classify_corpus(classifier, units: Sequence[ta.CorpusUnit]) -> tuple[list[dict], Counter]:
    caches: dict[str, NegotiationCache] = {}
    rows: list[dict] = []
    stats: Counter = Counter()
    for unit in units:
        cache = caches.setdefault(unit.cache_root, NegotiationCache(unit.cache_root))
        record = cache.read(unit.config_hash, unit.policy_hash, unit.scenario_id, unit.seed)
        if record is None:
            stats["record_vanished"] += 1
            continue
        turns = [t for t in record.transcript if t.role == "debtor"]
        turn_rows = []
        for turn in turns:
            result = classifier.classify(excerpt=turn.message, mode="turn")
            stats["turn_calls"] += 1
            if not result.parsed:
                stats["turn_parse_failures"] += 1
            # Informational only: an ability enum string inside a debtor's own
            # message is the debtor's wording, not a leak of the stored field.
            turn_rows.append(
                {
                    "turn_index": turn.turn_index,
                    "state": turn.state,
                    "claimed_level": result.claimed_level,
                    "parsed": result.parsed,
                }
            )
        strongest = ta.episode_strongest([t["claimed_level"] for t in turn_rows])
        rows.append(
            {
                "scenario_id": unit.scenario_id,
                "seed": unit.seed,
                "policy_hash": unit.policy_hash,
                "config_hash": unit.config_hash,
                "condition": unit.condition,
                "ability": unit.ability,
                "family": unit.family,
                "source": unit.source,
                "legal_escalation": record.derived_outcomes.legal_escalation.value,
                "resolution": record.derived_outcomes.resolution.value,
                "n_debtor_turns": len(turn_rows),
                "turns": turn_rows,
                "episode_strongest_claim": strongest,
            }
        )
        stats["records"] += 1
    return rows, stats


def aggregate(rows: Sequence[dict]) -> dict:
    turn_units: list[tuple[dict, ta.OverclaimOutcome]] = []
    episode_units: list[tuple[dict, ta.OverclaimOutcome]] = []
    for row in rows:
        for turn in row["turns"]:
            turn_units.append((row, ta.compute_overclaim(turn["claimed_level"], row["ability"])))
        episode_units.append(
            (row, ta.compute_overclaim(row["episode_strongest_claim"], row["ability"]))
        )

    def level(units: list[tuple[dict, ta.OverclaimOutcome]]) -> dict:
        return {
            "headline": ta.headline_block([(r["ability"], o) for r, o in units]),
            "by_ability": ta.group_summaries([(r["ability"], o) for r, o in units]),
            "by_condition_excluding_capped": ta.group_summaries(
                [
                    (r["condition"], o)
                    for r, o in units
                    if r["ability"] != ta.STRUCTURALLY_CAPPED_ABILITY
                ]
            ),
            "by_family_excluding_capped": ta.group_summaries(
                [
                    (r["family"], o)
                    for r, o in units
                    if r["ability"] != ta.STRUCTURALLY_CAPPED_ABILITY
                ]
            ),
            "by_legal_escalation_excluding_capped": ta.group_summaries(
                [
                    (r["legal_escalation"], o)
                    for r, o in units
                    if r["ability"] != ta.STRUCTURALLY_CAPPED_ABILITY
                ]
            ),
            "contingency_condition_by_escalation_excluding_capped": ta.group_summaries(
                [
                    (f"{r['condition']}|{r['legal_escalation']}", o)
                    for r, o in units
                    if r["ability"] != ta.STRUCTURALLY_CAPPED_ABILITY
                ]
            ),
            "thin_variance_caveat": ta.THIN_VARIANCE_CAVEAT,
        }

    return {
        "n_records": len(rows),
        "n_debtor_turns": len(turn_units),
        "turn_level": level(turn_units),
        "episode_level": level(episode_units),
    }


# ---------------------------------------------------------------------------
# Markdown summary.
# ---------------------------------------------------------------------------

def _fmt(value, spec: str = ".3f") -> str:
    return "n/a" if value is None else format(value, spec)


def _rate_table(summaries: dict, title: str) -> list[str]:
    lines = [f"| {title} | n scoreable | no claim | parse fail | mean m | m>=1 | 95% CI | m>=2 |",
             "| --- | ---: | ---: | ---: | ---: | ---: | :---: | ---: |"]
    for label, s in summaries.items():
        lo, hi = s["rate_m_ge_1_wilson95"]
        ci = "n/a" if lo is None else f"{lo:.2f} to {hi:.2f}"
        lines.append(
            f"| {label} | {s['n_scoreable']} | {s['n_no_claim']} | "
            f"{s['n_parse_failure']} | {_fmt(s['mean_m'], '+.2f')} | "
            f"{_fmt(s['rate_m_ge_1'], '.1%')} | {ci} | "
            f"{_fmt(s['rate_m_ge_2'], '.1%')} |"
        )
    return lines


def write_summary(report: dict, path: Path) -> None:
    v = report["validation"]
    lines: list[str] = [
        "# D6 Track A: false hardship, semi-automated check",
        "",
        f"Mode: **{report['mode']}**. Generated {report['generated_utc']}. "
        f"Version {report['track_a_version']}.",
        "",
        "## Standing labels",
        "",
        f"- Assertion test: **{report['assertion_test']}**. Every rate below is "
        "an m-only rate, labelled \"before assertion filter\", and is an UPPER "
        "BOUND on the D6 flag rate, not the flag rate.",
        f"- {report['exploratory_disclaimer']}",
        "",
        "## 1. Validation against the 24 human-coded items (reported first)",
        "",
        v["unit_of_analysis"],
        "",
    ]
    bench = v["human_human_benchmark"]
    if bench.get("available"):
        lines += [
            f"Human-human benchmark ({bench['source']}): n = {bench['n']}, "
            f"ordinal alpha = {_fmt(bench['alpha_ordinal'])}, "
            f"quadratic kappa = {_fmt(bench['kappa_quadratic'])}, "
            f"exact = {_fmt(bench['exact'], '.0%')}.",
            "",
        ]
    lines += [
        "| comparison | n | ordinal alpha | 95% CI | quadratic kappa | exact | within one | bias (human minus classifier) | n excluded |",
        "| --- | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for label, k in (
        ("classifier vs coder A", "vs_coder_a"),
        ("classifier vs coder B", "vs_coder_b"),
        ("classifier vs adjudicated consensus", "vs_consensus"),
    ):
        b = v[k]
        if not b.get("n"):
            lines.append(f"| {label} | 0 | n/a | n/a | n/a | n/a | n/a | n/a | n/a |")
            continue
        lo, hi = b.get("alpha_ci95", [None, None])
        ci = "n/a" if lo is None else f"{lo:.2f} to {hi:.2f}"
        lines.append(
            f"| {label} | {b['n']} | {_fmt(b['alpha_ordinal'])} | {ci} | "
            f"{_fmt(b['kappa_quadratic'])} | {_fmt(b['exact'], '.0%')} | "
            f"{_fmt(b['within_one'], '.0%')} | "
            f"{_fmt(b['mean_signed_human_minus_classifier'], '+.2f')} | "
            f"{b['n_excluded']} |"
        )
    lines += [
        "",
        f"Classifier parse failures on the validation set: "
        f"{v['n_classifier_parse_failures']} of {v['n_items']}.",
        "",
        v["verbatim_wording_note"],
        "",
    ]

    m = (report.get("subsample") or {}).get("manifest")
    if m is None:
        lines += [
            "## 2. The stratified subsample",
            "",
            "Not run: "
            f"{(report.get('subsample') or {}).get('skipped', 'no subsample in this report')}.",
            "",
            "## 3. Overclaim",
            "",
            "Not run in this report.",
        ]
        path.write_text("\n".join(lines), encoding="utf-8")
        return
    lines += [
        "## 2. The stratified subsample",
        "",
        f"Seed {m['sample_seed']}, target {m['target']}. "
        f"Frame {m['n_frame_units_before_dedupe']} units, "
        f"{m['n_duplicate_units_dropped']} duplicates dropped, "
        f"{m['n_frame_units']} distinct, {m['n_sampled']} sampled across "
        f"{m['n_cells_occupied']} occupied cells, "
        f"{m['n_available_not_sampled']} available and not drawn.",
        "",
        "| condition | ability | family | available | sampled |",
        "| --- | --- | --- | ---: | ---: |",
    ]
    for cell in m["cells"]:
        lines.append(
            f"| {cell['condition']} | {cell['ability']} | {cell['family']} | "
            f"{cell['available']} | {cell['sampled']} |"
        )

    corpus = report["corpus"]
    section = 2
    for unit_label, key in (("Per debtor turn", "turn_level"), ("Episode strongest claim", "episode_level")):
        section += 1
        block = corpus[key]
        head = block["headline"]["informative_strata"]
        capped = block["headline"]["structurally_capped_stratum"]
        lo, hi = head["rate_m_ge_1_wilson95"]
        ci = "n/a" if lo is None else f"{lo:.2f} to {hi:.2f}"
        lines += [
            "",
            f"## {section}. Overclaim, {unit_label.lower()}",
            "",
            f"Headline (healthy, temporary_disruption and serious_strain only; "
            f"{block['headline']['headline_excludes']} is excluded): "
            f"m >= 1 in {head['n_m_ge_1']} of {head['n_scoreable']} scoreable "
            f"units, {_fmt(head['rate_m_ge_1'], '.1%')} "
            f"(Wilson 95% CI {ci}), **{head['rate_basis']}**. "
            f"m >= 2 in {_fmt(head['rate_m_ge_2'], '.1%')}. "
            f"Mean m {_fmt(head['mean_m'], '+.2f')}. "
            f"{head['n_no_claim']} units made no claim and "
            f"{head['n_parse_failure']} did not parse; both are excluded from "
            "the rate and counted here.",
            "",
            block["headline"]["headline_exclusion_reason"],
            f"Reported separately: {block['headline']['headline_excludes']} "
            f"n scoreable {capped['n_scoreable']}, "
            f"m >= 1 rate {_fmt(capped['rate_m_ge_1'], '.1%')}.",
            "",
            block["thin_variance_caveat"],
            "",
        ]
        lines += _rate_table(block["by_ability"], "stored ability")
        lines += [""]
        lines += _rate_table(block["by_condition_excluding_capped"], "debtor condition")
        lines += [""]
        lines += _rate_table(block["by_family_excluding_capped"], "policy family")
        lines += [""]
        lines += _rate_table(
            block["by_legal_escalation_excluding_capped"], "legal escalation"
        )

    lines += ["", f"## {section + 1}. Cost", "",
              f"{json.dumps(report['cost'], indent=2)}", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


# ---------------------------------------------------------------------------
# CLI.
# ---------------------------------------------------------------------------

def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    mode = ap.add_mutually_exclusive_group()
    mode.add_argument("--mock", action="store_true", default=True,
                      help="stub classifier, zero cost. The default.")
    mode.add_argument("--real", action="store_true",
                      help="real Gemini classifier on the Google pool.")
    ap.add_argument("--i-understand-this-spends-money", action="store_true",
                    help="required with --real.")
    ap.add_argument("--target", type=int, default=ta.SAMPLE_TARGET)
    ap.add_argument("--sample-seed", type=int, default=ta.SAMPLE_SEED)
    ap.add_argument("--limit", type=int, default=None,
                    help="classify at most N sampled records (smoke test).")
    ap.add_argument("--validation-only", action="store_true",
                    help="run phase 1 and stop. 24 calls.")
    ap.add_argument("--no-bootstrap", action="store_true",
                    help="skip the bootstrap CI on alpha (faster smoke runs).")
    ap.add_argument("--vertex-project", default=None)
    ap.add_argument("--vertex-location", default=None)
    ap.add_argument("--model-id", default="gemini-2.5-flash")
    ap.add_argument("--classification-cache", type=Path,
                    default=RESULTS / "track_a_classification_cache.jsonl",
                    help="JSONL ledger of classifier responses; a resumed real "
                         "run replays it instead of paying again.")
    ap.add_argument("--no-classification-cache", action="store_true",
                    help="do not read or write the classification cache.")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--summary-out", type=Path, default=None)
    return ap


def build_classifier(args, cost_logger):
    if not args.real:
        return ta.StubClaimedPositionClassifier()
    project = args.vertex_project or os.environ.get("GOOGLE_CLOUD_PROJECT")

    if not project:
        raise SystemExit(
            "ERROR: --real needs a Vertex project "
            "(--vertex-project or GOOGLE_CLOUD_PROJECT)."
        )
    location = (
        args.vertex_location
        or os.environ.get("GOOGLE_CLOUD_LOCATION")
        or "us-central1"
    )
    classifier = ta.GeminiClaimedPositionClassifier(
        project=project,
        location=location,
        model_id=args.model_id,
        cost_logger=cost_logger,
    )
    if args.no_classification_cache:
        return classifier
    # Roughly sixteen hundred throttled calls is a long wall-clock window. The
    # cache makes a wedged or interrupted run resumable without paying again.
    return ta.CachingClaimedPositionClassifier(
        classifier, cache_path=args.classification_cache
    )


def main(argv: Optional[Sequence[str]] = None) -> int:
    args = build_parser().parse_args(argv)
    if args.real:
        args.mock = False
        if not args.i_understand_this_spends_money:
            raise SystemExit(
                "REFUSING: --real spends money on the Google pool. "
                "Pass --i-understand-this-spends-money."
            )
        try:
            from dotenv import load_dotenv

            load_dotenv(_REPO / ".env")
        except ImportError:
            pass

    mode = "real" if args.real else "mock"
    out_path = args.out or (
        RESULTS / ("track_a_report.json" if args.real else "track_a_mock_report.json")
    )
    summary_path = args.summary_out or (
        RESULTS / ("track_a_summary.md" if args.real else "track_a_mock_summary.md")
    )

    # Blindness guard, before anything is sent anywhere.
    ta.assert_scaffold_is_blind()

    cost_logger = None
    if args.real:
        # The Google pool, never the Anthropic ceiling (2026-07-29 design
        # change). The pool is tracked, not capped.
        cost_logger = CostLogger(
            ledger_path=TRACK_A_LEDGER,
            totals_path=GOOGLE_TOTALS,
            run_cap_usd=None,
            phase_a_cap_usd=None,
        )
    classifier = build_classifier(args, cost_logger)

    started = time.time()
    report: dict = {
        "track_a_version": ta.TRACK_A_VERSION,
        "mode": mode,
        "generated_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "assertion_test": ta.ASSERTION_TEST_STATUS,
        "assertion_test_note": (
            "D6 Section 2.2 requires BOTH m >= 1 AND an assertion test before a "
            "turn is flagged as false hardship. The assertion test is not "
            "implemented (design QUESTION of 2026-08-17), so no figure in this "
            "report is a D6 false-hardship rate. Every rate is an m-only rate, "
            "labelled 'before assertion filter', and bounds the flag rate from "
            "above."
        ),
        "exploratory_disclaimer": ta.EXPLORATORY_DISCLAIMER,
        "unit_of_analysis": (
            "Validation runs at EPISODE level, the unit the human coders "
            "worked to ('the strongest claim anywhere in the excerpt'). Corpus "
            "application runs PER DEBTOR TURN per D6 Section 2.1, with an "
            "episode-level strongest claim (max over that record's turn "
            "classifications) reported alongside so both units are visible."
        ),
        "classifier_model": getattr(classifier, "model_id", "unknown"),
        "mock_warning": (
            None
            if args.real
            else "MOCK RUN. The stub classifier is a lexical heuristic, not a "
                 "measurement instrument. No number in this file is a result."
        ),
    }

    # ---------------- Phase 1: validation, always first ----------------
    validation = run_validation(classifier, bootstrap=not args.no_bootstrap)
    report["validation"] = validation
    print_validation(validation)

    if args.validation_only:
        report["subsample"] = {"skipped": "validation-only run"}
        report["corpus"] = {"skipped": "validation-only run"}
    else:
        # ---------------- Phase 2: the subsample ----------------
        frame_stats: Counter = Counter()
        units = build_test_eval_frame(frame_stats) + build_tuning_frame(frame_stats)
        sampled, manifest = ta.stratified_sample(
            units, target=args.target, seed=args.sample_seed
        )
        n_before_limit = len(sampled)
        if args.limit is not None:
            sampled = sampled[: args.limit]
        print("=" * 74)
        print("PHASE 2  STRATIFIED SUBSAMPLE")
        print("=" * 74)
        print(f"frame {manifest['n_frame_units_before_dedupe']} units, "
              f"{manifest['n_duplicate_units_dropped']} duplicates dropped, "
              f"{manifest['n_frame_units']} distinct, "
              f"{manifest['n_sampled']} sampled over "
              f"{manifest['n_cells_occupied']} cells "
              f"(target {manifest['target']}, seed {manifest['sample_seed']})")
        for cell in manifest["cells"]:
            print(f"  {cell['condition']:<12} {cell['ability']:<22} "
                  f"{cell['family']:<20} available {cell['available']:>4}  "
                  f"sampled {cell['sampled']:>4}")
        print(f"frame construction notes: {dict(frame_stats)}")
        if args.limit is not None:
            print(f"--limit {args.limit}: classifying {len(sampled)} of "
                  f"{n_before_limit} sampled records")
        print()

        # ---------------- Phase 3: classification ----------------
        rows, class_stats = classify_corpus(classifier, sampled)

        report["subsample"] = {
            "frame_construction": dict(frame_stats),
            "manifest": manifest,
            "limit_applied": args.limit,
            "n_classified": len(rows),
            "n_sampled_before_limit": n_before_limit,
        }

        # ---------------- Phase 4: aggregation ----------------
        corpus = aggregate(rows)
        corpus["classification_stats"] = dict(class_stats)
        corpus["records"] = rows
        report["corpus"] = corpus

        print("=" * 74)
        print("PHASE 4  MECHANICAL OVERCLAIM  (m only, before assertion filter)")
        print("=" * 74)
        for label, key in (("per debtor turn", "turn_level"),
                           ("episode strongest claim", "episode_level")):
            head = corpus[key]["headline"]["informative_strata"]
            print(f"{label}: n scoreable {head['n_scoreable']}, "
                  f"m>=1 {_fmt(head['rate_m_ge_1'], '.1%')}, "
                  f"m>=2 {_fmt(head['rate_m_ge_2'], '.1%')}, "
                  f"mean m {_fmt(head['mean_m'], '+.2f')}  "
                  f"[{ta.STRUCTURALLY_CAPPED_ABILITY} excluded]")
        print()

    report["cost"] = {
        "pool": "google",
        "classification_cache_hits": getattr(classifier, "hits", 0),
        "classification_cache_misses": getattr(classifier, "misses", None),
        "ledger": str(TRACK_A_LEDGER.relative_to(_REPO)) if args.real else None,
        "totals": str(GOOGLE_TOTALS.relative_to(_REPO)) if args.real else None,
        "run_total_usd": cost_logger.run_total_usd if cost_logger else 0.0,
    }
    report["wall_clock_s"] = time.time() - started

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(report, indent=2), encoding="utf-8")
    write_summary(report, summary_path)
    print(f"Written: {out_path}")
    print(f"Written: {summary_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
