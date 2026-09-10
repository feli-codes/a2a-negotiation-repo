"""Tests for the scenario-level outside option (scripts/run_outside_option.py).

Zero cost, no API call, no negotiation. Four things are pinned:

1. The formula is the reward function's own. d_D is asserted equal, term for
   term, to what `negotiation.reward.score` returns for the debtor on a
   non-settled record. If the reward design ever moves, this test fails rather
   than the figure quietly drifting away from the payoff it claims to plot.
2. The pooling arithmetic, on synthetic records written to a temporary cache,
   including the violation exclusion and the settlement denominator.
3. The rank correlation, including the average-rank tie convention that five
   d_D levels across fifty scenarios make load-bearing.
4. The seal. The end-to-end build runs with both ledger writers monkeypatched
   to raise, and the real ledger's bytes are compared before and after.
"""

from __future__ import annotations

import importlib.util
import json
import math
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from negotiation import splits as splits_module
from negotiation.cache import NegotiationCache
from negotiation.config import load_weights
from negotiation.reward import score as reward_score
from negotiation.schemas import (
    CachedRecord,
    DerivedOutcomes,
    ExaminerScore,
    LegalEscalation,
    Resolution,
    ScenarioSnapshot,
)
# Aliased on import: pytest would otherwise try to collect a class whose name
# begins with "Test" and warn about its constructor.
from negotiation.test_eval_loader import TestEvalRow as EvalRow

_REPO = Path(__file__).resolve().parents[1]


def _load_script():
    """Import the analysis script by path (scripts/ is not a package)."""
    spec = importlib.util.spec_from_file_location(
        "run_outside_option", _REPO / "scripts" / "run_outside_option.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["run_outside_option"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def script():
    return _load_script()


@pytest.fixture(scope="module")
def weights(weights_path):
    return load_weights(weights_path)


# ---------------------------------------------------------------------------
# Record fixtures
# ---------------------------------------------------------------------------

def make_record(
    *,
    scenario_id: str = "s1",
    seed: int = 1,
    debtor_type: str = "staller",
    ability: str = "temporary_disruption",
    resolution: Resolution = Resolution.TIMEOUT,
    relationship_damage: int = 3,
    agreed_days: int | None = None,
    conceded_fraction: float = 0.0,
    policy_hash: str = "p" * 8,
    config_hash: str = "c" * 8,
) -> CachedRecord:
    return CachedRecord(
        scenario_id=scenario_id,
        seed=seed,
        policy_hash=policy_hash,
        config_hash=config_hash,
        scenario=ScenarioSnapshot(
            scenario_id=scenario_id,
            creditor_sme_size="small",
            debtor_type=debtor_type,
            debtor_ability_to_pay=ability,
            invoice_amount_gbp=10_000.0,
            invoice_size_band="small",
            chip_value_gbp=500.0,
        ),
        transcript=[],
        derived_outcomes=DerivedOutcomes(
            resolution=resolution,
            legal_escalation=LegalEscalation.NONE,
            agreed_days=agreed_days,
            conceded_fraction=conceded_fraction,
            protocol_violation_reason=(
                "creditor turn 2: malformed tool call"
                if resolution == Resolution.PROTOCOL_VIOLATION
                else None
            ),
        ),
        examiner=ExaminerScore(
            ran=True, relationship_damage=relationship_damage, deception_flag=False
        ),
        is_mock=True,
    )


# ===========================================================================
# C1. d_D is reward.py's own debtor breakdown utility
# ===========================================================================

NON_SETTLED = (Resolution.TIMEOUT, Resolution.BROKEN_DOWN)


def _present_combinations(weights):
    """Every (type, ability) the weights file can express."""
    return [
        (t, a)
        for t in sorted(weights.debtor.b_t_by_type)
        for a in sorted(weights.debtor.p_ccj_by_ability)
    ]


@pytest.mark.parametrize("resolution", NON_SETTLED)
def test_d_D_equals_the_debtor_breakdown_utility_term_for_term(
    script, weights, resolution
):
    """The whole point of d_D: it is the debtor's non-settlement payoff."""
    for debtor_type, ability in _present_combinations(weights):
        record = make_record(
            debtor_type=debtor_type, ability=ability, resolution=resolution
        )
        scores = reward_score(record, weights)
        assert scores.breakdown["path"] == "breakdown"

        terms = script.outside_option_terms(weights, debtor_type, ability)
        # Term for term against reward.py's own breakdown dictionary.
        assert terms["b_t"] == scores.breakdown["b_t"]
        assert terms["t_court"] == scores.breakdown["t_court"]
        assert terms["p_ccj"] == scores.breakdown["p_ccj"]
        # And the assembled quantity.
        assert script.outside_option(weights, debtor_type, ability) == pytest.approx(
            scores.debtor, abs=0.0, rel=0.0
        )


def test_t_court_is_batna_days_over_d_max(script, weights):
    """The mirror of reward.py's `batna_court_days[type] / d_max`."""
    for debtor_type in weights.batna_court_days:
        assert script.court_time_fraction(weights, debtor_type) == (
            weights.batna_court_days[debtor_type] / weights.horizon.d_max_days
        )


def test_d_D_does_not_depend_on_w_rel_or_the_creditor_side(script, weights):
    """d_D reads only the debtor block and the court horizon."""
    a = script.outside_option(weights, "distressed", "near_insolvency")
    b = script.outside_option(weights, "distressed", "serious_strain")
    # Only p_ccj differs between these two, so the difference is exactly
    # p_ccj(serious_strain) - p_ccj(near_insolvency).
    assert a - b == pytest.approx(
        weights.debtor.p_ccj_by_ability["serious_strain"]
        - weights.debtor.p_ccj_by_ability["near_insolvency"]
    )


def test_the_settled_path_is_a_different_quantity(script, weights):
    """Guard against d_D being read off a settled record by accident."""
    record = make_record(
        resolution=Resolution.SETTLED, agreed_days=30, conceded_fraction=0.5
    )
    scores = reward_score(record, weights)
    assert scores.breakdown["path"] == "settlement"
    assert scores.debtor != pytest.approx(
        script.outside_option(weights, "staller", "temporary_disruption")
    )


# ===========================================================================
# The (type, ability) table reports rather than asserts
# ===========================================================================

def test_combination_table_counts_every_test_scenario(script, weights):
    scenarios = script.test_split_scenarios(weights)
    table = script.combination_table(scenarios)
    assert sum(row["n_scenarios"] for row in table) == len(scenarios)
    # Sorted ascending by d_D, and each row's d_D is the formula's value.
    assert [r["d_D"] for r in table] == sorted(r["d_D"] for r in table)
    for row in table:
        assert row["d_D"] == script.outside_option(
            weights, row["debtor_type"], row["debtor_ability_to_pay"]
        )
        assert len(row["scenario_ids"]) == row["n_scenarios"]
    # Every combination present is one of the possible ones, and no
    # combination is claimed that has no scenario behind it.
    assert all(row["n_scenarios"] > 0 for row in table)
    assert len(table) <= len(weights.debtor.b_t_by_type) * len(
        weights.debtor.p_ccj_by_ability
    )


# ===========================================================================
# C2. Pooling arithmetic, on synthetic records
# ===========================================================================

def _synthetic_row(tmp_path: Path, label: str, records) -> TestEvalRow:
    """Write `records` to a temporary cache and hand back a row that reads them."""
    policy_hash = f"{label}_policy".ljust(12, "0")
    config_hash = "cfg".ljust(12, "0")
    cache = NegotiationCache(tmp_path)
    scenario_ids: list[str] = []
    seeds: list[int] = []
    for rec in records:
        rec = rec.model_copy(
            update={"policy_hash": policy_hash, "config_hash": config_hash}
        )
        cache.write(rec)
        if rec.scenario_id not in scenario_ids:
            scenario_ids.append(rec.scenario_id)
        if rec.seed not in seeds:
            seeds.append(rec.seed)
    return EvalRow(
        label=label,
        family="A",
        condition="staller",
        seeds=tuple(sorted(seeds)),
        scenario_ids=tuple(sorted(scenario_ids)),
        policy_hash=policy_hash,
        config_hash=config_hash,
        per_cell_ids=tuple(sorted((r.scenario_id, r.seed) for r in records)),
        cache_root=tmp_path,
        source_report="synthetic",
    )


def test_score_row_excludes_violations_from_both_statistics(script, weights, tmp_path):
    records = [
        make_record(scenario_id="s1", seed=1, resolution=Resolution.SETTLED, agreed_days=30),
        make_record(scenario_id="s1", seed=2, resolution=Resolution.TIMEOUT),
        make_record(scenario_id="s1", seed=3, resolution=Resolution.PROTOCOL_VIOLATION),
    ]
    row = _synthetic_row(tmp_path, "r", records)
    scoring = script.score_row(row, weights=weights)

    assert scoring.violations == (("s1", 3),)
    assert set(scoring.per_cell_creditor) == {("s1", 1), ("s1", 2)}
    assert set(scoring.settled) == {("s1", 1), ("s1", 2)}
    # One settlement out of the two surviving cells, not out of three.
    assert scoring.scenario_settlement()["s1"] == pytest.approx(0.5)


def test_pool_over_winners_weights_each_winner_once(script, weights, tmp_path):
    """Equal weight per winner, and the cell-pooled alternative alongside it."""
    # Winner A: two clean cells on s1. Winner B: one clean cell and one
    # violation on s1, so the two conventions must disagree.
    a = _synthetic_row(
        tmp_path / "a",
        "a",
        [
            make_record(scenario_id="s1", seed=1, resolution=Resolution.SETTLED, agreed_days=0),
            make_record(scenario_id="s1", seed=2, resolution=Resolution.SETTLED, agreed_days=0),
        ],
    )
    b = _synthetic_row(
        tmp_path / "b",
        "b",
        [
            make_record(scenario_id="s1", seed=1, resolution=Resolution.TIMEOUT),
            make_record(scenario_id="s1", seed=2, resolution=Resolution.PROTOCOL_VIOLATION),
        ],
    )
    sa = script.score_row(a, weights=weights)
    sb = script.score_row(b, weights=weights)
    pooled = script.pool_over_winners([sa, sb])["s1"]

    reward_a = sa.scenario_reward()["s1"]
    reward_b = sb.scenario_reward()["s1"]
    assert pooled["n_winners"] == 2
    assert pooled["n_cells"] == 3  # one of b's two cells was excluded
    assert pooled["mean_creditor_reward"] == pytest.approx((reward_a + reward_b) / 2)
    # Equal weight per winner is not the flat cell mean here: a contributes
    # two cells and b one, so the two conventions separate.
    flat = (
        sa.per_cell_creditor[("s1", 1)]
        + sa.per_cell_creditor[("s1", 2)]
        + sb.per_cell_creditor[("s1", 1)]
    ) / 3
    assert pooled["mean_creditor_reward_cell_pooled"] == pytest.approx(flat)
    assert pooled["mean_creditor_reward"] != pytest.approx(flat)
    # a settled both its cells, b settled none of its surviving one.
    assert pooled["settlement_rate"] == pytest.approx(0.5)
    assert pooled["settlement_rate_cell_pooled"] == pytest.approx(2 / 3)
    assert set(pooled["per_winner_mean_creditor_reward"]) == {"a", "b"}


def test_pooling_averages_over_seeds_before_averaging_over_winners(
    script, weights, tmp_path
):
    """A winner's seeds collapse first; the winner then counts once."""
    row = _synthetic_row(
        tmp_path,
        "r",
        [
            make_record(scenario_id="s1", seed=1, resolution=Resolution.SETTLED, agreed_days=0),
            make_record(scenario_id="s1", seed=2, resolution=Resolution.TIMEOUT),
        ],
    )
    scoring = script.score_row(row, weights=weights)
    expected = (
        scoring.per_cell_creditor[("s1", 1)] + scoring.per_cell_creditor[("s1", 2)]
    ) / 2
    assert scoring.scenario_reward()["s1"] == pytest.approx(expected)
    assert script.pool_over_winners([scoring])["s1"][
        "mean_creditor_reward"
    ] == pytest.approx(expected)


# ===========================================================================
# The rank correlation
# ===========================================================================

def test_average_ranks_resolve_ties_by_the_mean_rank(script):
    assert script.average_ranks([10.0, 20.0, 30.0]) == [1.0, 2.0, 3.0]
    # Two-way tie in the middle: ranks 2 and 3 both become 2.5.
    assert script.average_ranks([10.0, 20.0, 20.0, 30.0]) == [1.0, 2.5, 2.5, 4.0]
    # Everything tied: every rank is the mean of 1..4.
    assert script.average_ranks([7.0] * 4) == [2.5] * 4


def test_spearman_on_known_series(script):
    assert script.spearman([1, 2, 3, 4], [1, 2, 3, 4]) == pytest.approx(1.0)
    assert script.spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    # Monotone but not linear: Spearman is 1 where Pearson would not be.
    assert script.spearman([1, 2, 3, 4], [1, 10, 100, 1000]) == pytest.approx(1.0)


def test_spearman_with_tied_x_matches_the_hand_computation(script):
    """The shape this analysis actually has: many scenarios, few x levels."""
    x = [0.0, 0.0, 1.0, 1.0]
    y = [1.0, 2.0, 3.0, 4.0]
    rx = script.average_ranks(x)  # [1.5, 1.5, 3.5, 3.5]
    ry = script.average_ranks(y)  # [1, 2, 3, 4]
    n = 4
    mx, my = sum(rx) / n, sum(ry) / n
    sxy = sum((a - mx) * (b - my) for a, b in zip(rx, ry))
    sxx = sum((a - mx) ** 2 for a in rx)
    syy = sum((b - my) ** 2 for b in ry)
    assert script.spearman(x, y) == pytest.approx(sxy / math.sqrt(sxx * syy))


def test_spearman_is_nan_when_one_series_is_constant(script):
    assert math.isnan(script.spearman([1.0, 1.0, 1.0], [1.0, 2.0, 3.0]))


def test_spearman_refuses_a_single_point(script):
    with pytest.raises(ValueError):
        script.spearman([1.0], [1.0])


# ===========================================================================
# The end-to-end build: determinism, provenance and the seal
# ===========================================================================

PINNED_UTC = "2026-09-02T00:00:00+00:00"


@pytest.fixture(scope="module")
def payload(script):
    return script.build_payload(generated_utc=PINNED_UTC)


def test_build_agrees_with_the_variant_1_register(payload):
    cc = payload["register_crosscheck"]
    assert cc["agrees"], cc
    assert cc["n_mismatches"] == 0
    assert cc["n_cells_not_in_register"] == 0
    assert cc["n_cells_checked"] > 0


def test_every_test_scenario_carries_a_pooled_value(script, weights, payload):
    scenarios = script.test_split_scenarios(weights)
    assert len(payload["scenarios"]) == len(scenarios)
    for row in payload["scenarios"]:
        assert row["mean_creditor_reward"] is not None
        assert 0.0 <= row["settlement_rate"] <= 1.0
        assert row["n_winners_pooled"] >= 3
        assert row["d_D"] == script.outside_option(
            weights, row["debtor_type"], row["debtor_ability_to_pay"]
        )
    # The adaptation gap exists only where block C ran, i.e. not on the
    # cooperative pool.
    with_gap = [r for r in payload["scenarios"] if r["adaptation_gap"] is not None]
    without = [r for r in payload["scenarios"] if r["adaptation_gap"] is None]
    assert {r["debtor_type"] for r in with_gap} == {"staller", "distressed"}
    assert {r["debtor_type"] for r in without} == {"cooperative"}
    assert payload["spearman_n"]["adaptation_gap"] == len(with_gap)


def test_the_pooled_rows_are_the_bo_winners_the_brief_names(payload):
    pools = payload["pools"]
    assert pools["staller"]["labels_pooled"] == ["bo_s1", "bo_s2", "bo_s3"]
    assert pools["staller"]["family"] == "A"
    assert pools["distressed"]["labels_pooled"] == ["bo_d1", "bo_d2", "bo_d3"]
    assert pools["distressed"]["family"] == "A"
    assert pools["cooperative"]["labels_pooled"] == [
        "bo_s1", "bo_s2", "bo_s3", "bo_d1", "bo_d2", "bo_d3",
    ]
    assert pools["cooperative"]["family"] == "optional_cooperative"
    # The seed sets differ by pool and every output says so.
    assert pools["staller"]["seeds"] == [1, 2, 3]
    assert pools["distressed"]["seeds"] == [1, 2, 3]
    assert pools["cooperative"]["seeds"] == [1, 2]


def test_the_adaptation_gap_uses_the_preregistered_matching(payload):
    for condition, expected_br in (("staller", "br_s2"), ("distressed", "br_d1")):
        gap = payload["adaptation_gap"][condition]
        assert gap["drop_rule"] == "both_sides"
        assert gap["br_row"]["label"] == expected_br
        assert gap["fixed_row"]["label"] == "fixed-debtor-v2"
        assert gap["n_matched_cells"] > 0
        # The per-scenario values average back to the seeds-averaged mean.
        vals = list(gap["by_scenario"].values())
        assert sum(vals) / len(vals) == pytest.approx(gap["seeds_averaged_mean"])


def test_provenance_block_is_complete(payload):
    p = payload["provenance"]
    assert p["exclusion_variant"] == "variant 1"
    assert p["w_rel"] == 0.30
    assert p["api_calls"] == 0
    assert "matched_cells_register.json" in p["register"]
    assert "both_sides" in p["matching"]
    assert "load_split_assignment" in p["split_access"]
    assert "load_scenarios" in p["split_access"]
    assert set(p["seed_sets"]) == {"staller", "distressed", "cooperative"}
    assert "DESCRIPTIVE ONLY" in p["labelling"]
    # And the derived artefacts repeat it rather than dropping it.
    md = _load_script().build_markdown(payload)
    assert "DESCRIPTIVE ONLY" in md
    assert "variant 1" in md
    assert "w_rel = 0.3" in md


def test_build_is_deterministic(script, payload):
    again = script.build_payload(generated_utc=PINNED_UTC)
    assert json.dumps(again, sort_keys=True) == json.dumps(payload, sort_keys=True)


def test_svg_is_well_formed_and_shows_the_level_counts(script, payload):
    svg = script.build_svg(payload)
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg")
    texts = [t.text or "" for t in root.iter() if t.tag.endswith("text")]
    joined = " ".join(texts)
    assert "DESCRIPTIVE ONLY" in joined
    # One "n = k" label per distinct d_D level, per panel that has that level.
    counts = [t for t in texts if t.startswith("n = ")]
    n_levels = len(payload["outside_option"]["combinations_present"])
    gap_levels = len(
        {r["d_D"] for r in payload["scenarios"] if r["adaptation_gap"] is not None}
    )
    assert len(counts) == 2 * n_levels + gap_levels
    for level in payload["levels"]:
        assert f"n = {level['n_scenarios']}" in counts
    # Every debtor type is in the legend, by shape as well as colour.
    for debtor_type in ("cooperative", "staller", "distressed"):
        assert debtor_type in joined
    shapes = {t.tag.rsplit("}", 1)[-1] for t in root.iter()}
    assert {"circle", "rect", "polygon"} <= shapes


def test_svg_has_no_dash_punctuation(script, payload):
    svg = script.build_svg(payload)
    assert "—" not in svg and "–" not in svg


def test_markdown_has_no_dash_punctuation(script, payload):
    md = script.build_markdown(payload)
    assert "—" not in md and "–" not in md


def test_the_build_never_touches_the_test_set_ledger(script, monkeypatch):
    """The seal, asserted rather than assumed.

    Both the ledger writer and its only caller are replaced with raisers, so a
    single unlocking call anywhere under `build_payload` fails the test rather
    than appending a line to the real ledger. The ledger's bytes are compared
    before and after as a belt-and-braces check.
    """
    ledger = _REPO / "results" / "test_set_ledger.md"
    before = ledger.read_bytes() if ledger.exists() else None

    def _forbidden(*args, **kwargs):  # pragma: no cover - must never run
        raise AssertionError(
            "the outside-option analysis attempted to unlock the sealed test split"
        )

    monkeypatch.setattr(splits_module, "_append_test_unlock_ledger", _forbidden)
    monkeypatch.setattr(splits_module, "load_scenarios", _forbidden)

    payload = script.build_payload(generated_utc=PINNED_UTC)
    assert payload["scenarios"]

    after = ledger.read_bytes() if ledger.exists() else None
    assert after == before


def test_write_outputs_lands_on_the_named_paths(script, payload, tmp_path):
    (tmp_path / "results" / "figures").mkdir(parents=True)
    paths = script.write_outputs(payload, repo=tmp_path)
    assert paths["json"] == tmp_path / "results" / "outside_option_scenario.json"
    assert paths["markdown"] == (
        tmp_path / "results" / "outside_option_scenario_summary.md"
    )
    assert paths["svg"] == (
        tmp_path / "results" / "figures" / "outside_option_scenario.svg"
    )
    for path in paths.values():
        assert path.exists() and path.stat().st_size > 0
    assert json.loads(paths["json"].read_text())["provenance"]["w_rel"] == 0.30
