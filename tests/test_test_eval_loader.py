"""Tests for the sealed-test evaluation loader. All mock, zero cost.

Four things can silently be wrong in this module and each has a block below.

1. Parsing. The four report families have three different row shapes
   (`policies`, `rows`, `cells`) under four different section keys. A family
   parsed into the wrong shape would silently drop rows rather than fail, so
   every family is parsed from a synthetic report and its rows asserted.
2. Cache reads. A cell named by a report and absent from the cache must raise
   rather than shrink the block, because a block scored on the cells that
   happen to be present is a different estimand from the one the run paid for.
3. Seed restriction. The S=2 column is taken by narrowing a three-seed row, so
   the narrowing has to drop cells and keep scenarios.
4. The seal. The loader must never reach `splits.load_scenarios(split="test")`,
   whose ledger append would record an unlock that is not happening. The test
   below makes the ledger append itself raise, then runs the loader end to end.

The synthetic-corpus builder lives here and is reused by
tests/test_test_side_analysis.py.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from negotiation import splits as splits_module
from negotiation.analysis import rescore_records
from negotiation.cache import NegotiationCache
from negotiation.config import load_weights
from negotiation.mock_client import run_mock_negotiation
from negotiation.schemas import Resolution
from negotiation.splits import load_split_assignment
from negotiation.test_eval_loader import (
    TestEvalLoaderError as LoaderError,
)
from negotiation.test_eval_loader import load_test_eval_report
from negotiation.test_eval_loader import (
    test_scenario_debtor_types as build_test_scenario_debtor_types,
)
from negotiation.test_eval_loader import test_scenario_strata as build_test_scenario_strata

# ===========================================================================
# Synthetic corpus builder
# ===========================================================================

SCENARIOS_PER_TYPE = {"staller": 4, "distressed": 3, "cooperative": 3}
BASE_SEEDS = (1, 2)
TOP_UP_SEEDS = (1, 2, 3)

STALLER_LABELS = (
    "bo_s1",
    "bo_s2",
    "bo_s3",
    "cmaes_s1",
    "cmaes_s2",
    "cmaes_s3",
    "random_s1",
    "random_s2",
)
DISTRESSED_LABELS = ("bo_d1", "bo_d2", "bo_d3")
COOP_CROSS_LABELS = ("coop_20260821", "coop_20260822")


def _h(name: str) -> str:
    return hashlib.sha256(name.encode()).hexdigest()[:12]


CONFIG_HASH = _h("synthetic-test-eval-config")

#: Cells deliberately turned into protocol violations, so the matched-cell
#: machinery has something to drop. Keyed by (policy label, condition); the
#: integer is an index into that condition's scenario list, paired with a seed.
VIOLATION_PLAN: dict[tuple[str, str], tuple[tuple[int, int], ...]] = {
    ("COOP", "distressed"): ((0, 1),),
    ("br_d1", "distressed"): ((1, 2),),
    ("F30", "staller"): ((1, 1),),
}


def _scenarios_by_type(repo_root: Path) -> dict[str, list[dict]]:
    """The first few test-split scenarios of each debtor type.

    Read straight from the frozen benchmark joined against data/splits.json.
    No ledger line: this is the same pure path the loader itself uses.
    """
    rows = json.loads((repo_root / "data" / "benchmark.json").read_text())
    assignment = load_split_assignment()
    by_type: dict[str, list[dict]] = {}
    for r in sorted(rows, key=lambda x: x["scenario_id"]):
        if assignment.get(r["scenario_id"]) == "test":
            by_type.setdefault(r["debtor_type"], []).append(r)
    return {t: by_type[t][: SCENARIOS_PER_TYPE[t]] for t in SCENARIOS_PER_TYPE}


class SyntheticCorpus:
    """A complete synthetic results directory: four reports and a mock cache."""

    def __init__(self, dest: Path, repo_root: Path):
        self.dest = dest
        self.dest.mkdir(parents=True, exist_ok=True)
        self.scenarios = _scenarios_by_type(repo_root)
        self.cache = NegotiationCache(self.dest / "test_eval_cache")
        self.weights = load_weights(repo_root / "config" / "weights.json")
        self._written: set[tuple[str, str, int]] = set()

    # -- record generation --------------------------------------------------

    def _record(self, label: str, scenario: dict, seed: int, condition: str, index: int):
        policy_hash = _h(label)
        record = run_mock_negotiation(
            scenario=scenario,
            seed=seed,
            policy_hash=policy_hash,
            config_hash=CONFIG_HASH,
        )
        # The legacy mock trajectory depends only on the seed, so without a
        # deterministic perturbation every policy would score identically and
        # every paired difference would be exactly zero, which would test
        # nothing. Perturb the two fields the reward actually reads.
        spread = int(hashlib.sha256(f"{label}|{scenario['scenario_id']}|{seed}".encode()).hexdigest(), 16)
        damage = 1 + (spread % 5)
        days = 5 + (spread // 5) % 40
        record = record.model_copy(
            update={
                "examiner": record.examiner.model_copy(
                    update={"relationship_damage": damage}
                ),
                "derived_outcomes": record.derived_outcomes.model_copy(
                    update={"agreed_days": days}
                ),
            }
        )
        if (index, seed) in VIOLATION_PLAN.get((label, condition), ()):
            record = record.model_copy(
                update={
                    "derived_outcomes": record.derived_outcomes.model_copy(
                        update={
                            "resolution": Resolution.PROTOCOL_VIOLATION,
                            "protocol_violation_reason": "synthetic fixture",
                        }
                    )
                }
            )
        return record

    def row(
        self,
        label: str,
        condition: str,
        seeds: tuple[int, ...],
        *,
        include_debtor: bool = False,
        include_per_cell_debtor: bool = False,
        **extra,
    ) -> dict:
        """Materialise one policy's records and return the report row for them."""
        scenarios = self.scenarios[condition]
        records = {}
        for index, scenario in enumerate(scenarios):
            for seed in seeds:
                record = self._record(label, scenario, seed, condition, index)
                key = (label, scenario["scenario_id"], seed)
                if key not in self._written:
                    self.cache.write(record)
                    self._written.add(key)
                records[(scenario["scenario_id"], seed)] = record
        scoring = rescore_records(records, weights=self.weights, w_rel=0.30)
        cells = sorted(scoring.per_cell_creditor)
        row = {
            "label": label,
            "policy_hash": _h(label),
            "config_hash": CONFIG_HASH,
            "per_cell_ids": [[sid, seed] for sid, seed in cells],
            "per_cell_creditor_rewards": [scoring.per_cell_creditor[c] for c in cells],
            "mean_creditor_reward": scoring.cell_mean_creditor,
            "n_cells": len(records),
            "cache_hits": 0,
            "new_cells": len(records),
            "n_violations_excluded": scoring.n_excluded,
        }
        if include_debtor:
            row["mean_debtor_utility"] = scoring.cell_mean_debtor
        if include_per_cell_debtor:
            row["per_cell_debtor_utilities"] = [
                scoring.per_cell_debtor[c] for c in cells
            ]
        row.update(extra)
        return row

    def condition_block(
        self, condition: str, seeds: tuple[int, ...], rows: list[dict], rows_key="policies"
    ) -> dict:
        return {
            "scenario_ids": [s["scenario_id"] for s in self.scenarios[condition]],
            "seeds": list(seeds),
            rows_key: rows,
        }

    # -- assembled report families -----------------------------------------

    def blocks(self, seeds_by_condition: dict[str, tuple[int, ...]]) -> dict:
        st = seeds_by_condition["staller"]
        di = seeds_by_condition["distressed"]
        block_a = {
            "staller": self.condition_block(
                "staller",
                st,
                [self.row(lab, "staller", st, arm=lab.split("_")[0]) for lab in STALLER_LABELS],
            ),
            "distressed": self.condition_block(
                "distressed",
                di,
                [self.row(lab, "distressed", di, arm="bo") for lab in DISTRESSED_LABELS],
            ),
        }
        block_b = {
            "staller": self.condition_block(
                "staller",
                st,
                [self.row(lab, "staller", st, arm="bo") for lab in DISTRESSED_LABELS],
            ),
            "distressed": self.condition_block(
                "distressed",
                di,
                [self.row(lab, "distressed", di, arm="bo") for lab in ("bo_s1", "bo_s2", "bo_s3")],
            ),
        }
        block_c = {}
        for condition, seeds, br_labels, frozen in (
            ("staller", st, ("br_s1", "br_s2"), "bo_s2"),
            ("distressed", di, ("br_d1", "br_d2"), "bo_d2"),
        ):
            rows = [
                self._debtor_row(lab, condition, seeds, kind="best_response")
                for lab in br_labels
            ]
            rows.append(self._debtor_row(frozen, condition, seeds, kind="fixed", label_override="fixed-debtor-v2"))
            block = self.condition_block(condition, seeds, rows, rows_key="rows")
            block["frozen_creditor"] = {
                "label": frozen,
                "arm": "bo",
                "condition": condition,
                "tag": f"step1_{condition}_synthetic",
                "confirmed_score": 0.9,
            }
            block_c[condition] = block
        block_d = {
            condition: self.condition_block(
                condition,
                seeds,
                [
                    self.row(
                        lab,
                        condition,
                        seeds,
                        kind="fixed_untuned_ablation",
                        source="synthetic",
                    )
                    for lab in ("COOP", "ESC")
                ],
            )
            for condition, seeds in (("staller", st), ("distressed", di))
        }
        return {"A": block_a, "B": block_b, "C": block_c, "D": block_d}

    def _debtor_row(
        self,
        label: str,
        condition: str,
        seeds: tuple[int, ...],
        *,
        kind: str,
        label_override: str | None = None,
    ) -> dict:
        row = self.row(
            label,
            condition,
            seeds,
            include_debtor=True,
            include_per_cell_debtor=True,
            kind=kind,
        )
        if label_override:
            row["label"] = label_override
        return row

    def optional_cooperative(self) -> dict:
        return {
            "cooperative": {
                **self.condition_block(
                    "cooperative",
                    BASE_SEEDS,
                    [
                        self.row(lab, "cooperative", BASE_SEEDS, arm="bo")
                        for lab in ("bo_s1", "bo_s2", "bo_s3", "bo_d1", "bo_d2", "bo_d3")
                    ],
                ),
                "descriptive_only": True,
            }
        }

    def frontier(self) -> dict:
        return {
            "disclosure": "synthetic frontier disclosure",
            "policy_labels": ["F10", "F20", "F30"],
            "kind": "fixed_untuned_frontier",
            "source": "synthetic",
            "conditions": {
                condition: self.condition_block(
                    condition,
                    BASE_SEEDS,
                    [
                        self.row(
                            lab,
                            condition,
                            BASE_SEEDS,
                            kind="fixed_untuned_frontier",
                            source="synthetic",
                        )
                        for lab in ("F10", "F20", "F30")
                    ],
                )
                for condition in ("staller", "distressed", "cooperative")
            },
        }

    def robustness(self) -> dict:
        conditions = {}
        for condition, adversary in (("staller", "br_s1"), ("distressed", "br_d1")):
            cells = []
            for creditor, creditor_condition in (
                ("bo_s1", "staller"),
                ("bo_s2", "staller"),
                ("bo_s3", "staller"),
                ("bo_d1", "distressed"),
                ("bo_d2", "distressed"),
                ("bo_d3", "distressed"),
            ):
                label = f"{creditor}|{adversary}"
                row = self.row(
                    label,
                    condition,
                    BASE_SEEDS,
                    include_debtor=True,
                    creditor_label=creditor,
                    creditor_condition=creditor_condition,
                    creditor_arm="bo",
                    adversary_label=adversary,
                    adversary_condition=condition,
                    dedicated_adversary=(creditor_condition == condition and creditor.endswith("2")),
                    paired=True,
                )
                cells.append(row)
            block = self.condition_block(condition, BASE_SEEDS, cells, rows_key="cells")
            block["adversary"] = adversary
            conditions[condition] = block
        return {
            "rule": "synthetic robustness rule",
            "upward_bias_disclosure": "synthetic upward bias disclosure",
            "dedicated_adversary_disclosure": "synthetic dedicated adversary disclosure",
            "common_adversaries": {"staller": "br_s1", "distressed": "br_d1"},
            "conditions": conditions,
        }

    def cooperative_cross(self) -> dict:
        conditions = {
            condition: self.condition_block(
                condition,
                BASE_SEEDS,
                [
                    self.row(
                        lab,
                        condition,
                        BASE_SEEDS,
                        kind="cooperative_tuned_cross",
                        tuned_condition="cooperative",
                    )
                    for lab in COOP_CROSS_LABELS
                ],
            )
            for condition in ("staller", "distressed", "cooperative")
        }
        out_of_condition = {}
        pooled = {}
        n_cells = {}
        for lab in COOP_CROSS_LABELS:
            means = []
            total, count = 0.0, 0
            for condition in ("staller", "distressed"):
                row = next(
                    r for r in conditions[condition]["policies"] if r["label"] == lab
                )
                means.append(row["mean_creditor_reward"])
                total += sum(row["per_cell_creditor_rewards"])
                count += len(row["per_cell_creditor_rewards"])
            out_of_condition[lab] = sum(means) / len(means)
            pooled[lab] = total / count
            n_cells[lab] = count
        return {
            "kind": "cooperative_tuned_cross",
            "policies": [{"label": lab} for lab in COOP_CROSS_LABELS],
            "conditions": conditions,
            "out_of_condition_mean_by_policy": out_of_condition,
            "out_of_condition_cell_pooled_by_policy": pooled,
            "out_of_condition_n_cells_by_policy": n_cells,
            "out_of_condition_rule": "synthetic rule",
            "note": "synthetic",
        }

    # -- writing ------------------------------------------------------------

    def write_all(self) -> Path:
        two = {"staller": BASE_SEEDS, "distressed": BASE_SEEDS}
        three = {"staller": TOP_UP_SEEDS, "distressed": TOP_UP_SEEDS}

        s2 = {
            "tag": "test_eval_synth",
            "mode": "mock",
            "generated_utc": "2026-01-01T00:00:00+00:00",
            "blocks": self.blocks(two),
        }
        s2["ablation"] = _ablation_from_blocks(s2["blocks"])
        _write(self.dest / "test_eval_real_report.json", s2)

        s3_blocks = self.blocks(three)
        s3_blocks["optional_cooperative"] = self.optional_cooperative()
        s3 = {
            "tag": "test_eval_synth_s3",
            "mode": "mock",
            "generated_utc": "2026-01-02T00:00:00+00:00",
            "blocks": s3_blocks,
            "ablation": _ablation_from_blocks(s3_blocks),
        }
        _write(self.dest / "test_eval_real_s3_report.json", s3)

        phase_b = {
            "tag": "phase_b_synth",
            "mode": "mock",
            "generated_utc": "2026-01-03T00:00:00+00:00",
            "blocks": self.blocks(two),
            "frontier": self.frontier(),
            "robustness": self.robustness(),
        }
        _write(self.dest / "phase_b_steps12_real_report.json", phase_b)

        coop = {
            "tag": "coop_cross_synth",
            "mode": "mock",
            "generated_utc": "2026-01-04T00:00:00+00:00",
            "cooperative_cross": self.cooperative_cross(),
        }
        _write(self.dest / "phase_b_coop_cross_real_report.json", coop)
        return self.dest


def _ablation_from_blocks(blocks: dict) -> dict:
    out = {}
    for condition, block in blocks["D"].items():
        means = {r["label"]: r["mean_creditor_reward"] for r in block["policies"]}
        out[condition] = {
            "mean_creditor_reward_by_policy": means,
            "coop_minus_esc": means["COOP"] - means["ESC"],
            "n_cells_by_policy": {r["label"]: r["n_cells"] for r in block["policies"]},
        }
    return out


def _write(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2))


@pytest.fixture(scope="module")
def synthetic_results(tmp_path_factory, repo_root) -> Path:
    dest = tmp_path_factory.mktemp("synthetic_test_eval") / "results"
    return SyntheticCorpus(dest, repo_root).write_all()


# ===========================================================================
# 1. Parsing every report family
# ===========================================================================

def test_parses_blocks_a_to_d_and_optional_cooperative(synthetic_results: Path):
    report = load_test_eval_report(synthetic_results / "test_eval_real_s3_report.json")
    families = {r.family for r in report.rows}
    assert families == {"A", "B", "C", "D", "optional_cooperative"}

    a_staller = report.select(family="A", condition="staller")
    assert [r.label for r in a_staller] == sorted(STALLER_LABELS)
    row = report.one(family="A", condition="staller", label="bo_s1")
    assert row.seeds == TOP_UP_SEEDS
    assert row.condition == "staller"
    assert len(row.scenario_ids) == SCENARIOS_PER_TYPE["staller"]
    assert len(row.grid_cells) == SCENARIOS_PER_TYPE["staller"] * 3
    assert row.arm == "bo"
    assert row.source_report == "test_eval_real_s3_report.json"

    # Block C uses `rows`, not `policies`, and carries the debtor side.
    c_rows = {r.label for r in report.select(family="C", condition="staller")}
    assert c_rows == {"br_s1", "br_s2", "fixed-debtor-v2"}
    fixed = report.one(family="C", condition="staller", label="fixed-debtor-v2")
    assert fixed.kind == "fixed"
    assert fixed.mean_debtor_utility_reported is not None

    # The optional cooperative block only exists at two seeds.
    coop = report.one(
        family="optional_cooperative", condition="cooperative", label="bo_s1"
    )
    assert coop.seeds == BASE_SEEDS
    assert coop.seed_set_label == "S2"


def test_parses_frontier_and_robustness(synthetic_results: Path):
    report = load_test_eval_report(synthetic_results / "phase_b_steps12_real_report.json")
    frontier = report.select(family="frontier", condition="staller")
    assert [r.label for r in frontier] == ["F10", "F20", "F30"]
    assert all(r.seeds == BASE_SEEDS for r in frontier)

    # The robustness family keys `cells` by creditor and adversary jointly, so
    # the row label has to carry both or the six cells collide in threes.
    cells = report.select(family="robustness", condition="staller")
    assert len(cells) == 6
    assert {r.label for r in cells} == {
        f"{c}_vs_br_s1" for c in ("bo_s1", "bo_s2", "bo_s3", "bo_d1", "bo_d2", "bo_d3")
    }
    dedicated = [r for r in cells if r.dedicated_adversary]
    assert [r.adversary_label for r in dedicated] == ["br_s1"]
    assert dedicated[0].label == "bo_s2_vs_br_s1"


def test_parses_cooperative_cross(synthetic_results: Path):
    report = load_test_eval_report(
        synthetic_results / "phase_b_coop_cross_real_report.json"
    )
    assert {r.family for r in report.rows} == {"cooperative_cross"}
    assert len(report.rows) == 6  # two policies on three conditions
    row = report.one(
        family="cooperative_cross", condition="staller", label="coop_20260821"
    )
    assert row.kind == "cooperative_tuned_cross"
    assert row.seeds == BASE_SEEDS


def test_select_preserves_requested_label_order(synthetic_results: Path):
    report = load_test_eval_report(synthetic_results / "test_eval_real_s3_report.json")
    got = report.select(
        family="A", condition="staller", labels=["bo_s3", "bo_s1", "bo_s2"]
    )
    assert [r.label for r in got] == ["bo_s3", "bo_s1", "bo_s2"]


def test_one_raises_when_the_label_is_absent(synthetic_results: Path):
    report = load_test_eval_report(synthetic_results / "test_eval_real_s3_report.json")
    with pytest.raises(LoaderError, match="expected exactly one row"):
        report.one(family="A", condition="staller", label="not_a_policy")


# ===========================================================================
# 2. Records and re-scoring
# ===========================================================================

def test_records_round_trip_into_rescore_records(synthetic_results: Path, weights_path):
    report = load_test_eval_report(synthetic_results / "test_eval_real_s3_report.json")
    row = report.one(family="A", condition="staller", label="bo_s1")
    records = row.records()
    assert set(records) == set(row.grid_cells)
    scoring = rescore_records(
        records, weights=load_weights(weights_path), w_rel=0.30
    )
    # The recomputation must reproduce the mean the report stored, exactly.
    assert scoring.cell_mean_creditor == pytest.approx(
        row.mean_creditor_reward_reported, abs=1e-12
    )
    # And the surviving set must be the report's per_cell_ids, recomputed.
    assert set(scoring.per_cell_creditor) == set(row.per_cell_ids)


def test_violation_cells_are_in_the_cache_and_dropped_by_rescoring(
    synthetic_results: Path, weights_path
):
    """The grid is read whole; the violation exclusion is recomputed, not read."""
    report = load_test_eval_report(synthetic_results / "test_eval_real_s3_report.json")
    row = report.one(family="D", condition="distressed", label="COOP")
    records = row.records()
    assert len(records) == len(row.grid_cells)
    violations = [
        c
        for c, r in records.items()
        if r.derived_outcomes.resolution == Resolution.PROTOCOL_VIOLATION
    ]
    assert len(violations) == 1
    assert violations[0] not in set(row.per_cell_ids)
    scoring = rescore_records(records, weights=load_weights(weights_path), w_rel=0.30)
    assert scoring.n_excluded == 1
    assert set(scoring.per_cell_creditor) == set(row.per_cell_ids)


def test_missing_cell_raises_loudly(synthetic_results: Path, tmp_path):
    """A cell the report names and the cache does not hold is a hard error."""
    report = load_test_eval_report(synthetic_results / "test_eval_real_s3_report.json")
    row = report.one(family="A", condition="staller", label="bo_s1")
    orphan = row.__class__(**{**row.__dict__, "cache_root": tmp_path / "empty_cache"})
    with pytest.raises(LoaderError) as excinfo:
        orphan.records()
    message = str(excinfo.value)
    assert "missing from" in message
    assert "Refusing to analyse an incomplete block" in message


def test_missing_single_cell_raises_even_when_the_rest_are_present(
    synthetic_results: Path, tmp_path
):
    report = load_test_eval_report(synthetic_results / "test_eval_real_s3_report.json")
    row = report.one(family="A", condition="staller", label="bo_s1")
    import shutil

    dest = tmp_path / "holed_cache"
    shutil.copytree(synthetic_results / "test_eval_cache", dest)
    victim = next(
        p
        for p in (dest / row.config_hash[:8] / row.policy_hash[:8]).glob("*.json")
    )
    victim.unlink()
    holed = row.__class__(**{**row.__dict__, "cache_root": dest})
    with pytest.raises(LoaderError, match="1 cell"):
        holed.records()


# ===========================================================================
# 3. Seed restriction
# ===========================================================================

def test_restrict_seeds_narrows_cells_and_keeps_scenarios(synthetic_results: Path):
    report = load_test_eval_report(synthetic_results / "test_eval_real_s3_report.json")
    row = report.one(family="A", condition="staller", label="bo_s1")
    narrowed = row.restrict_seeds((1, 2))
    assert narrowed.seeds == (1, 2)
    assert narrowed.seed_set_label == "S2"
    assert narrowed.scenario_ids == row.scenario_ids
    assert len(narrowed.grid_cells) == len(row.scenario_ids) * 2
    assert all(seed in (1, 2) for _sid, seed in narrowed.per_cell_ids)
    assert set(narrowed.records()) == set(narrowed.grid_cells)
    # The original is untouched: restriction returns a copy.
    assert row.seeds == TOP_UP_SEEDS


def test_restrict_seeds_refuses_a_seed_the_row_never_ran(synthetic_results: Path):
    report = load_test_eval_report(synthetic_results / "test_eval_real_s3_report.json")
    row = report.one(
        family="optional_cooperative", condition="cooperative", label="bo_s1"
    )
    with pytest.raises(LoaderError, match="only ran seeds"):
        row.restrict_seeds((1, 2, 3))


def test_restricted_row_reproduces_the_two_seed_report(synthetic_results: Path, weights_path):
    """Narrowing the three-seed row must equal the two-seed run exactly."""
    weights = load_weights(weights_path)
    s3 = load_test_eval_report(synthetic_results / "test_eval_real_s3_report.json")
    s2 = load_test_eval_report(synthetic_results / "test_eval_real_report.json")
    for label in ("bo_s1", "cmaes_s2", "random_s1"):
        narrowed = s3.one(family="A", condition="staller", label=label).restrict_seeds(
            (1, 2)
        )
        twin = s2.one(family="A", condition="staller", label=label)
        got = rescore_records(narrowed.records(), weights=weights, w_rel=0.30)
        ref = rescore_records(twin.records(), weights=weights, w_rel=0.30)
        assert got.cell_mean_creditor == pytest.approx(ref.cell_mean_creditor, abs=1e-12)


# ===========================================================================
# 4. Strata, and the seal
# ===========================================================================

def test_strata_builder_covers_the_test_split_only(repo_root: Path):
    strata = build_test_scenario_strata()
    assignment = load_split_assignment()
    benchmark = {
        r["scenario_id"]: r
        for r in json.loads((repo_root / "data" / "benchmark.json").read_text())
    }
    assert strata
    assert set(strata) == {k for k, v in assignment.items() if v == "test"}
    for sid, stratum in strata.items():
        assert stratum == (
            benchmark[sid]["invoice_size_band"],
            benchmark[sid]["days_overdue_band"],
        )
    # And nothing from another split leaked in.
    assert not any(assignment[sid] != "test" for sid in strata)


def test_debtor_types_builder_agrees_with_the_recorded_composition():
    types = build_test_scenario_debtor_types()
    counts: dict[str, int] = {}
    for t in types.values():
        counts[t] = counts.get(t, 0) + 1
    # COMMS_LOG 2026-08-04 records the sealed composition, which is public.
    assert counts == {"staller": 18, "distressed": 15, "cooperative": 17}


def test_loader_never_appends_to_the_test_unlock_ledger(
    synthetic_results: Path, repo_root: Path, weights_path, monkeypatch
):
    """The seal. End to end with the ledger append itself booby-trapped.

    `splits.load_scenarios(split="test")` appends a line to
    results/test_set_ledger.md. This analysis reads cached records and the pure
    split assignment, so it must never reach that path. Making the append
    raise turns a silent unlock into a test failure.
    """

    def _boom(*args, **kwargs):  # pragma: no cover - must never be reached
        raise AssertionError(
            "the test-side loader reached splits._append_test_unlock_ledger; "
            "that would record an unlock which is not happening"
        )

    monkeypatch.setattr(splits_module, "_append_test_unlock_ledger", _boom)

    ledger = repo_root / "results" / "test_set_ledger.md"
    before = ledger.read_bytes() if ledger.exists() else None

    strata = build_test_scenario_strata()
    weights = load_weights(weights_path)
    total_cells = 0
    for name in (
        "test_eval_real_report.json",
        "test_eval_real_s3_report.json",
        "phase_b_steps12_real_report.json",
        "phase_b_coop_cross_real_report.json",
    ):
        report = load_test_eval_report(synthetic_results / name)
        assert report.rows
        for row in report.rows:
            records = row.records()
            total_cells += len(records)
            scoring = rescore_records(records, weights=weights, w_rel=0.30)
            assert scoring.by_scenario_creditor
            for sid in scoring.by_scenario_creditor:
                assert sid in strata
    assert total_cells > 0

    after = ledger.read_bytes() if ledger.exists() else None
    assert after == before, "the sealed-split ledger was modified by the analysis"


def test_load_scenarios_test_still_refuses_without_an_unlock():
    """Guard on the guard: the seal itself is still armed."""
    with pytest.raises(PermissionError):
        splits_module.load_scenarios("test")
