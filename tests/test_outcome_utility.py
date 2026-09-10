"""Tests for scripts/run_outcome_utility.py. All mock, zero cost.

The table this script emits replaces an out-of-repository ad hoc pipeline whose
figures included five protocol-violation records, so the tests target exactly
the places where the port could quietly inherit the same defect:

1. Loader coverage. Every row family the brief names must reach the table, and
   the one family it excludes must not. A silently missing family would show up
   as a table with fewer policies, which nobody would notice.
2. The violation exclusion. A flagged record must leave N, the settlement
   denominator and every utility mean. The difference against the ad hoc
   convention is checked against a hand recomputation, so the exclusion is
   demonstrated rather than asserted.
3. Determinism. The report is a pure function of the cache and the weights.
4. The seal. `splits.load_scenarios(split="test")` is never reached, so
   results/test_set_ledger.md is not appended to.

The synthetic corpus is built by tests/test_test_eval_loader.py and loaded here
by path, the same way tests/test_test_side_analysis.py loads it.
"""

from __future__ import annotations

import importlib.util
import json
from pathlib import Path

import pytest

from negotiation import splits as splits_module
from negotiation.analysis import rescore_records
from negotiation.config import load_weights, with_w_rel
from negotiation.matching import is_violation
from negotiation.reward import score as reward_score
from negotiation.schemas import Resolution


def _load_by_path(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def rou(repo_root: Path):
    """The script under test, loaded as a module."""
    return _load_by_path(
        "run_outcome_utility_under_test",
        repo_root / "scripts" / "run_outcome_utility.py",
    )


@pytest.fixture(scope="module")
def fixture_module(repo_root: Path):
    return _load_by_path(
        "test_eval_loader_fixtures_ou", repo_root / "tests" / "test_test_eval_loader.py"
    )


@pytest.fixture(scope="module")
def synthetic_dir(tmp_path_factory, repo_root: Path, fixture_module) -> Path:
    dest = tmp_path_factory.mktemp("synthetic_outcome_utility") / "results"
    return fixture_module.SyntheticCorpus(dest, repo_root).write_all()


@pytest.fixture(scope="module")
def weights(repo_root: Path):
    return load_weights(repo_root / "config" / "weights.json")


@pytest.fixture(scope="module")
def corpus(rou, synthetic_dir: Path, weights):
    return rou.OutcomeCorpus(synthetic_dir, weights)


@pytest.fixture(scope="module")
def report(rou, corpus, synthetic_dir: Path):
    return rou.build_report(corpus, results_dir=synthetic_dir)


# ===========================================================================
# 1. Loader coverage
# ===========================================================================

def test_every_named_row_family_reaches_the_table(rou, corpus):
    """All seven families of the brief, and not the eighth."""
    families = {
        row.family for rows in corpus.groups.values() for _alias, row in rows
    }
    assert families == set(rou.FAMILIES)
    assert "robustness" not in families
    assert rou.FAMILIES == (
        "A",
        "B",
        "C",
        "D",
        "optional_cooperative",
        "frontier",
        "cooperative_cross",
    )


def test_every_condition_carries_the_policies_it_should(report):
    by_condition = report["per_policy"]["by_condition"]
    assert set(by_condition) == {"staller", "distressed", "cooperative"}
    staller = by_condition["staller"]["policies"]
    # block A, block B, block C, block D, the frontier and the cooperative cross
    for label in ("bo_s1", "bo_d1", "fixed-debtor-v2", "COOP", "F10", "coop_20260821"):
        assert label in staller, label
    cooperative = by_condition["cooperative"]["policies"]
    assert "bo_s1" in cooperative, "the optional cooperative block is missing"


def test_a_row_pools_every_report_family_that_names_it(rou, corpus):
    """One policy, several reports, one de-duplicated record set."""
    _records, provenance = corpus.group_records("staller", "bo_s1")
    sources = {r["source_report"] for r in provenance["contributing_rows"]}
    assert len(sources) > 1, "bo_s1 on staller is named by more than one report"
    assert provenance["n_distinct_cells"] <= sum(
        r["n_grid_cells"] for r in provenance["contributing_rows"]
    )
    assert provenance["seed_union"] == sorted(provenance["seed_union"])


def test_a_row_that_named_two_cache_identities_is_refused(rou, corpus, monkeypatch):
    """Pooling records from two policies under one label must be a hard error."""
    from dataclasses import replace

    key = ("staller", "bo_s1")
    alias, row = corpus.groups[key][0]
    impostor = replace(row, policy_hash="0" * 64)
    monkeypatch.setitem(corpus.groups, key, [(alias, row), (alias, impostor)])
    corpus._records.pop(key, None)
    with pytest.raises(Exception, match="distinct cache identities"):
        corpus.group_records(*key)


def test_every_row_is_scored_at_the_tuned_central_weight(report):
    assert report["provenance"]["w_rel"] == 0.30
    assert report["provenance"]["scoring_function"] == (
        "negotiation.analysis.rescore_records"
    )


# ===========================================================================
# 2. The violation exclusion
# ===========================================================================

def test_a_flagged_record_leaves_n_the_rate_and_every_mean(rou, corpus, weights):
    """The synthetic COOP row carries one violation on the distressed pool."""
    records, _prov = corpus.group_records("distressed", "COOP")
    flagged = [c for c, r in records.items() if is_violation(r)]
    assert len(flagged) == 1, "the synthetic corpus should flag exactly one COOP cell"

    scoring = rescore_records(records, weights=weights, w_rel=0.30)
    ours = rou._outcome_block(records, scoring)
    theirs = rou._ad_hoc_block(records, weights, w_rel=0.30)

    assert ours["n_cells_scored"] == theirs["n_cells_scored"] - 1
    assert ours["n_violations_excluded"] == 1
    assert ours["violation_cells_excluded"] == [list(flagged[0])]

    # The ad hoc total is our total plus exactly the flagged record's score.
    dropped_value = reward_score(
        records[flagged[0]], with_w_rel(weights, 0.30)
    ).creditor
    assert theirs["u_overall"] * theirs["n_cells_scored"] == pytest.approx(
        ours["u_overall"] * ours["n_cells_scored"] + dropped_value
    )
    # A protocol violation is not a settlement, so the rate can only rise.
    assert records[flagged[0]].derived_outcomes.resolution != Resolution.SETTLED
    assert ours["settlement_rate"] > theirs["settlement_rate"]
    assert ours["n_settled"] == theirs["n_settled"]


def test_a_clean_row_is_identical_under_both_conventions(rou, corpus, weights):
    records, _prov = corpus.group_records("distressed", "ESC")
    assert not any(is_violation(r) for r in records.values())
    scoring = rescore_records(records, weights=weights, w_rel=0.30)
    ours = rou._outcome_block(records, scoring)
    theirs = rou._ad_hoc_block(records, weights, w_rel=0.30)
    for field in ("n_cells_scored", "n_settled", "settlement_rate", "u_overall"):
        assert ours[field] == pytest.approx(theirs[field])


def test_the_settlement_split_partitions_the_scored_cells(report):
    for blk in report["per_policy"]["by_condition"].values():
        for label, row in blk["policies"].items():
            assert row["n_settled"] + row["n_failed"] == row["n_cells_scored"], label
            assert (
                row["n_cells_scored"] + row["n_violations_excluded"]
                == row["n_grid_cells"]
            ), label
            if row["n_failed"] == 0:
                assert row["u_given_failed"] is None
            if row["n_settled"] == 0:
                assert row["u_given_settled"] is None


def test_the_arm_aggregates_pool_their_members_cells(report):
    arms = report["arms"]["arms"]
    assert arms, "no arm aggregate was produced"
    policies = report["per_policy"]["by_condition"]
    for name, arm in arms.items():
        members = [
            policies[arm["condition"]]["policies"][lab] for lab in arm["member_policies"]
        ]
        assert arm["n_cells_scored"] == sum(m["n_cells_scored"] for m in members), name
        assert arm["n_settled"] == sum(m["n_settled"] for m in members), name
        expected = sum(
            m["u_overall"] * m["n_cells_scored"] for m in members
        ) / arm["n_cells_scored"]
        assert arm["u_overall"] == pytest.approx(expected), name
    assert any(a["printed_by_the_ad_hoc_script"] for a in arms.values())


def test_the_report_states_its_descriptive_status_and_its_provenance(report):
    assert "NO INTERVALS" in report["banner"]
    assert "SUPERSEDES" in report["supersedes_the_ad_hoc_pipeline"]
    prov = report["provenance"]
    assert prov["cell_register_file"] == "results/matched_cells_register.json"
    assert prov["cell_register_variant"] == "1_matched_and_dropped_PREREGISTERED"
    assert prov["api_calls"] == 0 and prov["spend_usd"] == 0.0
    assert prov["seed_sets_by_report_and_family"], "no seed sets recorded"
    assert "robustness" in prov["row_family_excluded"]
    for blk in (report["per_policy"], report["arms"]):
        assert "DESCRIPTIVE" in blk["descriptive_status"]


# ===========================================================================
# 3. Determinism and rendering
# ===========================================================================

def test_the_report_is_deterministic(rou, synthetic_dir: Path, weights):
    def once() -> dict:
        corpus = rou.OutcomeCorpus(synthetic_dir, weights)
        built = rou.build_report(corpus, results_dir=synthetic_dir)
        built.pop("generated_utc")
        return built

    first, second = once(), once()
    assert json.dumps(first, sort_keys=True) == json.dumps(second, sort_keys=True)


def test_markdown_renders_and_honours_the_writing_conventions(rou, report):
    text = rou.render_markdown(report)
    for heading in (
        "# Outcome and utility by policy",
        "## Per policy, per condition",
        "## Arm aggregates",
        "## Reconciliation against the ad hoc pipeline",
        "## Provenance",
    ):
        assert heading in text
    assert "—" not in text, "em-dash used as punctuation"
    assert "–" not in text, "en-dash used as punctuation"


def test_cli_writes_both_outputs(rou, synthetic_dir: Path, tmp_path, repo_root: Path):
    out_json = tmp_path / "outcome_utility.json"
    out_md = tmp_path / "outcome_utility_summary.md"
    code = rou.main(
        [
            "--results-dir",
            str(synthetic_dir),
            "--weights",
            str(repo_root / "config" / "weights.json"),
            "--out-json",
            str(out_json),
            "--out-md",
            str(out_md),
            "--quiet",
        ]
    )
    assert code == 0
    payload = json.loads(out_json.read_text())
    assert payload["provenance"]["w_rel"] == 0.30
    assert out_md.read_text().startswith("# Outcome and utility by policy")


# ===========================================================================
# 4. Against the real sealed test evaluation
# ===========================================================================

def _real_corpus_available(repo_root: Path) -> bool:
    results = repo_root / "results"
    return (results / "test_eval_cache").exists() and all(
        (results / name).exists()
        for name in (
            "test_eval_real_report.json",
            "test_eval_real_s3_report.json",
            "phase_b_steps12_real_report.json",
            "phase_b_coop_cross_real_report.json",
        )
    )


@pytest.fixture(scope="module")
def real_report(rou, repo_root: Path, weights):
    if not _real_corpus_available(repo_root):
        pytest.skip("the sealed test-evaluation cache is not present in this checkout")
    results = repo_root / "results"
    return rou.build_report(
        rou.OutcomeCorpus(results, weights), results_dir=results
    )


def test_all_five_violation_touched_rows_reconcile_on_the_real_corpus(real_report):
    """Exactly the five rows the 2026-09-02 register flags, and only those."""
    recon = real_report["ad_hoc_reconciliation"]
    assert recon["all_five_affected_rows_present"] is True
    assert recon["n_rows_reconciled"] == 5
    total_flagged = 0
    for key, row in recon["rows"].items():
        assert row["applicable"] is True, key
        assert len(row["flagged_records_excluded"]) == 1, key
        total_flagged += 1
        # The exclusion removes exactly one cell and nothing else moves N.
        assert row["difference_ours_minus_ad_hoc"]["n_cells_scored"] == -1, key
        # A protocol violation is never a settlement, so the rate can only rise.
        assert row["difference_ours_minus_ad_hoc"]["settlement_rate"] > 0.0, key
    assert total_flagged == recon["n_flagged_records_in_the_test_evaluation"]


def test_the_ad_hoc_convention_reproduces_the_printed_figures(real_report):
    """Our numbers differ from the ad hoc ones only through the exclusion.

    Reproducing the ad hoc arithmetic digit for digit is what licenses the
    claim that the exclusion is the whole of the difference.
    """
    for key, row in real_report["ad_hoc_reconciliation"]["rows"].items():
        printed = row["ad_hoc_printed_figures"]
        if printed is None:
            continue
        # item3.txt quotes to four decimal places, so half a unit in the last
        # place is exact agreement rounded; the JSON report quotes in full.
        tolerance = 5e-5 if "item3.txt" in row["ad_hoc_source"] else 1e-12
        assert printed["max_divergence_against_printed"] <= tolerance, key
        assert printed["n_printed"] == printed["n_reproduced"], key


# ===========================================================================
# 5. The seal
# ===========================================================================

def test_the_whole_pass_never_touches_the_sealed_split_ledger(
    rou, synthetic_dir: Path, repo_root: Path, weights, monkeypatch
):
    def _boom(*args, **kwargs):  # pragma: no cover - must never be reached
        raise AssertionError(
            "run_outcome_utility reached splits._append_test_unlock_ledger"
        )

    monkeypatch.setattr(splits_module, "_append_test_unlock_ledger", _boom)
    ledger = repo_root / "results" / "test_set_ledger.md"
    before = ledger.read_bytes() if ledger.exists() else None

    corpus = rou.OutcomeCorpus(synthetic_dir, weights)
    built = rou.build_report(corpus, results_dir=synthetic_dir)
    assert built["record_counts"]["distinct_cached_records_read"] > 0

    after = ledger.read_bytes() if ledger.exists() else None
    assert after == before, "the sealed-split ledger was modified by this pass"
