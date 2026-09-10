"""Tests for the settlement-dominance analysis (scripts/run_settlement_dominance.py).

Mock mode only, zero cost. Every corpus used here is a temporary cache built
from `run_mock_negotiation` records plus hand-built records for the paths the
milestone 1 mock cannot produce (it always settles): a breakdown record, a
timeout record and a protocol violation.

The seal is asserted, not assumed: one test monkeypatches
`negotiation.splits._append_test_unlock_ledger` to raise, exercises the whole
loading and reporting path, and checks the real ledger file on disk is
byte-identical afterwards.
"""

from __future__ import annotations

import importlib.util
import itertools
import json
import math
import random
import sys
from pathlib import Path

import pytest

from negotiation.cache import NegotiationCache
from negotiation.config import load_weights, with_w_rel
from negotiation.hashing import config_hash, policy_hash
from negotiation.mock_client import run_mock_negotiation
from negotiation.reward import score as reward_score
from negotiation.schemas import Resolution


_REPO = Path(__file__).resolve().parents[1]


def _load_script():
    """Import the analysis script by path (scripts/ is not a package)."""
    spec = importlib.util.spec_from_file_location(
        "run_settlement_dominance", _REPO / "scripts" / "run_settlement_dominance.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["run_settlement_dominance"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def script():
    return _load_script()


@pytest.fixture(scope="module")
def weights(weights_path):
    return load_weights(weights_path)


# ---------------------------------------------------------------------------
# Fixture corpus
# ---------------------------------------------------------------------------

_PH_A = policy_hash([[0.1] * 5] * 5, "frag-v1-settlement-dominance-a")
_PH_B = policy_hash([[0.2] * 5] * 5, "frag-v1-settlement-dominance-b")
_CH = config_hash(
    negotiator_model_id="mock",
    examiner_model_id="mock",
    prompt_versions={"creditor": "0", "debtor": "0", "examiner": "0"},
    round_limit=6,
    reasoning_mode="off",
    debtor_policy_version="uniform",
    client_kind="mock",
)


def _mutated(record, *, resolution, policy_hash_override=None, seed=None):
    """A copy of a mock record forced onto another terminal outcome.

    The milestone 1 mock always settles, so the breakdown, timeout and
    protocol-violation paths are built by copying a settled record and
    rewriting only the derived-outcomes axis. Nothing in reward.py reads the
    transcript, so the copy is a legitimate exercise of the other branch.
    """
    new = record.model_copy(deep=True)
    new.derived_outcomes.resolution = resolution
    if resolution is Resolution.PROTOCOL_VIOLATION:
        new.derived_outcomes.protocol_violation_reason = "synthetic, for the test"
    if policy_hash_override is not None:
        new.policy_hash = policy_hash_override
    if seed is not None:
        new.seed = seed
    return new


@pytest.fixture(scope="module")
def temp_corpus(tmp_path_factory, benchmark_scenarios):
    """A two-root corpus with a known composition, written to a temp cache.

    Composition, by construction:
        policy A: 6 settled, 2 timeout, 1 broken_down, 1 protocol_violation
        policy B: 4 settled, 2 broken_down
    over two debtor types, so the cell analysis has more than two cells.
    """
    root_a = tmp_path_factory.mktemp("corpus") / "root_one"
    root_b = root_a.parent / "root_two"
    cache_a = NegotiationCache(root_a)
    cache_b = NegotiationCache(root_b)

    # Two distinct debtor types so cells are not degenerate.
    by_type: dict[str, list[dict]] = {}
    for s in benchmark_scenarios:
        by_type.setdefault(s["debtor_type"], []).append(s)
    types = sorted(by_type)[:2]
    assert len(types) == 2

    counts = {"settled": 0, "broken_down": 0, "timeout": 0, "protocol_violation": 0}
    seed_counter = itertools.count(101)

    def _emit(cache, scenario, ph, resolution):
        seed = next(seed_counter)
        base = run_mock_negotiation(
            scenario=scenario, seed=seed, policy_hash=ph, config_hash=_CH
        )
        if resolution is not Resolution.SETTLED:
            base = _mutated(base, resolution=resolution)
        cache.write(base)
        counts[resolution.value] += 1

    for i, dtype in enumerate(types):
        pool = by_type[dtype]
        # Policy A lands in root one.
        for j in range(3):
            _emit(cache_a, pool[j], _PH_A, Resolution.SETTLED)
        _emit(cache_a, pool[3], _PH_A, Resolution.TIMEOUT)
        if i == 0:
            _emit(cache_a, pool[4], _PH_A, Resolution.BROKEN_DOWN)
            _emit(cache_a, pool[5], _PH_A, Resolution.PROTOCOL_VIOLATION)
        # Policy B lands in root two.
        for j in range(6, 8):
            _emit(cache_b, pool[j], _PH_B, Resolution.SETTLED)
        _emit(cache_b, pool[8], _PH_B, Resolution.BROKEN_DOWN)

    return {
        "roots": [root_a, root_b],
        "counts": counts,
        "debtor_types": types,
    }


@pytest.fixture(scope="module")
def loaded(script, temp_corpus, weights):
    return script.load_corpus(
        "fixture", temp_corpus["roots"], weights=weights
    )


# ---------------------------------------------------------------------------
# 1. The additive reconstruction
# ---------------------------------------------------------------------------

def test_terms_reconstruct_creditor_reward_on_every_record(
    script, temp_corpus, weights
):
    """X1 + X2 + X3 + X4 must equal reward.score's creditor value exactly."""
    checked = 0
    for root in temp_corpus["roots"]:
        for record in NegotiationCache(root).iter_records():
            for w in script.W_REL_SWEEP:
                s = reward_score(record, with_w_rel(weights, float(w)))
                terms = script.terms_from_scores(s)
                assert len(terms) == 4
                script.check_additive(s, terms)
                assert abs(sum(terms) - s.creditor) < 1e-12
                checked += 1
    assert checked == 4 * sum(temp_corpus["counts"].values())


def test_check_additive_raises_when_the_terms_do_not_sum(script, sample_scenario, weights):
    s = reward_score(
        run_mock_negotiation(
            scenario=sample_scenario, seed=7, policy_hash=_PH_A, config_hash=_CH
        ),
        weights,
    )
    good = script.terms_from_scores(s)
    bad = (good[0] + 0.5, good[1], good[2], good[3])
    with pytest.raises(AssertionError):
        script.check_additive(s, bad)


def test_breakdown_path_zeroes_the_delay_and_concession_terms(
    script, sample_scenario, weights
):
    settled = run_mock_negotiation(
        scenario=sample_scenario, seed=7, policy_hash=_PH_A, config_hash=_CH
    )
    broken = _mutated(settled, resolution=Resolution.BROKEN_DOWN)
    s = reward_score(broken, with_w_rel(weights, 0.30))
    x1, x2, x3, x4 = script.terms_from_scores(s)
    assert s.breakdown["path"] == "breakdown"
    assert x2 == 0.0
    assert x3 == 0.0
    assert x1 == pytest.approx(
        s.breakdown["p_enforce"] * s.breakdown["delta_court"]
        - s.breakdown["c_court"]
    )
    assert x4 == pytest.approx(-0.30 * s.breakdown["rel"])


def test_relationship_term_is_identically_zero_at_w_rel_zero(script, loaded):
    """The w_rel = 0 column of the sweep must switch X4 off on every record."""
    i = list(script.W_REL_SWEEP).index(0.0)
    assert all(row.terms[i][3] == 0.0 for row in loaded.rows)


def test_missing_relationship_score_is_treated_as_no_damage(
    script, sample_scenario, weights
):
    """The examiner-not-ran convention found in reward.py, pinned."""
    record = run_mock_negotiation(
        scenario=sample_scenario, seed=7, policy_hash=_PH_A, config_hash=_CH
    )
    unscored = record.model_copy(deep=True)
    unscored.examiner.ran = False
    unscored.examiner.relationship_damage = None
    s = reward_score(unscored, with_w_rel(weights, 0.60))
    assert s.breakdown["rel"] == 0.0
    assert script.terms_from_scores(s)[3] == 0.0
    # Numerically identical to a record scored g = 1, which is the substance
    # of the convention and the reason it is disclosed in the report.
    g1 = record.model_copy(deep=True)
    g1.examiner.relationship_damage = 1
    assert reward_score(g1, with_w_rel(weights, 0.60)).creditor == s.creditor


# ---------------------------------------------------------------------------
# 2. Shapley equals covariance share
# ---------------------------------------------------------------------------

def _brute_force_shapley(term_matrix):
    """Shapley values of Var(sum of terms) over the four terms, by definition.

    Averaged over every permutation of the four terms, taking each term's
    marginal contribution to the variance of the running partial sum. This is
    the definition the report names; the script uses the closed form, and the
    two must agree.
    """
    import numpy as np

    n_terms = term_matrix.shape[1]
    totals = [0.0] * n_terms
    n_perm = 0
    for perm in itertools.permutations(range(n_terms)):
        running = np.zeros(term_matrix.shape[0])
        prev = 0.0
        for idx in perm:
            running = running + term_matrix[:, idx]
            cur = float(np.var(running, ddof=1))
            totals[idx] += cur - prev
            prev = cur
        n_perm += 1
    return [t / n_perm for t in totals]


def test_shapley_equals_covariance_share_on_synthetic_correlated_data(script):
    np = pytest.importorskip("numpy")
    rng = random.Random(20260831)
    n = 400
    rows = []
    for _ in range(n):
        a = rng.gauss(0.0, 1.0)
        b = rng.gauss(0.0, 1.0)
        # Deliberately correlated, with one term anti-correlated with the rest
        # so a negative covariance share is genuinely possible.
        rows.append(
            (
                1.0 + 2.0 * a,
                0.5 * a + 0.3 * b,
                -0.8 * a + 0.1 * b,
                0.4 * b - 0.2 * a,
            )
        )
    matrix = np.array(rows, dtype=float)

    brute = _brute_force_shapley(matrix)
    result = script.variance_decomposition(matrix)
    closed = [result["shapley_value_by_term"][t] for t in script.TERMS]

    for got, want in zip(closed, brute):
        assert got == pytest.approx(want, rel=1e-9, abs=1e-12)

    var_u = float(np.var(matrix.sum(axis=1), ddof=1))
    assert result["variance_creditor_reward"] == pytest.approx(var_u)
    assert sum(brute) == pytest.approx(var_u, rel=1e-9)


def test_shapley_shares_sum_to_one_on_the_fixture_corpus(script, loaded):
    import numpy as np

    for i, _w in enumerate(script.W_REL_SWEEP):
        matrix = np.array([r.terms[i] for r in loaded.rows], dtype=float)
        vd = script.variance_decomposition(matrix)
        assert vd["shapley_shares_sum"] == pytest.approx(1.0, abs=1e-12)
        assert sum(vd["shapley_share_percent_by_term"].values()) == pytest.approx(
            100.0, abs=1e-9
        )
        # The standalone ratios are a different quantity and need not sum to 1.
        assert vd["standalone_variance_ratio_note"].startswith("SENSITIVITY ONLY")


def test_variance_decomposition_refuses_a_single_record(script):
    import numpy as np

    with pytest.raises(ValueError):
        script.variance_decomposition(np.array([[1.0, 0.0, 0.0, 0.0]]))


# ---------------------------------------------------------------------------
# 3. Exclusions, counts and group means
# ---------------------------------------------------------------------------

def test_violations_are_excluded_and_counted(script, loaded, temp_corpus):
    counts = loaded.counts
    expected_total = sum(temp_corpus["counts"].values())
    assert counts["files_scanned_total"] == expected_total
    assert counts["protocol_violations_excluded"] == temp_corpus["counts"][
        "protocol_violation"
    ]
    assert counts["records_scored"] == expected_total - temp_corpus["counts"][
        "protocol_violation"
    ]
    assert counts["mock_records_excluded"] == 0  # run_mock_negotiation sets no flag
    assert counts["unsupported_schema_version_skipped"] == 0
    assert (
        counts["resolution_counts_before_exclusions"]
        == {k: v for k, v in sorted(temp_corpus["counts"].items()) if v}
    )
    assert not any(row.resolution == "protocol_violation" for row in loaded.rows)


def test_mock_flagged_records_are_excluded_and_counted(
    script, tmp_path, sample_scenario, weights
):
    cache = NegotiationCache(tmp_path / "mockroot")
    real = run_mock_negotiation(
        scenario=sample_scenario, seed=3, policy_hash=_PH_A, config_hash=_CH
    )
    cache.write(real)
    flagged = real.model_copy(deep=True)
    flagged.seed = 4
    flagged.is_mock = True
    cache.write(flagged)

    corpus = script.load_corpus("m", [tmp_path / "mockroot"], weights=weights)
    assert corpus.counts["files_scanned_total"] == 2
    assert corpus.counts["mock_records_excluded"] == 1
    assert corpus.counts["records_scored"] == 1


def test_settled_versus_non_settled_means(script, loaded, temp_corpus):
    i = list(script.W_REL_SWEEP).index(script.W_REL_TUNED)
    om = script.outcome_analysis(loaded.rows, i)

    settled = [r.creditor[i] for r in loaded.rows if r.resolution == "settled"]
    broken = [r.creditor[i] for r in loaded.rows if r.resolution == "broken_down"]
    timeout = [r.creditor[i] for r in loaded.rows if r.resolution == "timeout"]

    assert om["settled"]["n"] == temp_corpus["counts"]["settled"] == len(settled)
    assert om["broken_down"]["n"] == temp_corpus["counts"]["broken_down"]
    assert om["timeout"]["n"] == temp_corpus["counts"]["timeout"]
    assert om["non_settled_combined"]["n"] == len(broken) + len(timeout)

    assert om["settled"]["mean_creditor_reward"] == pytest.approx(
        sum(settled) / len(settled)
    )
    assert om["non_settled_combined"]["mean_creditor_reward"] == pytest.approx(
        sum(broken + timeout) / len(broken + timeout)
    )
    assert om["settled_minus_non_settled_gap"] == pytest.approx(
        om["settled"]["mean_creditor_reward"]
        - om["non_settled_combined"]["mean_creditor_reward"]
    )
    # Settlement dominates on this fixture, as it must: R = 1.0 against a
    # court BATNA well below it.
    assert om["settled_minus_non_settled_gap"] > 0
    assert om["settled"]["sd_creditor_reward"] is not None


def test_empty_outcome_group_is_reported_as_zero_not_omitted(script, loaded):
    """A resolution absent from a corpus must still appear, with n = 0."""
    i = 0
    rows = [r for r in loaded.rows if r.resolution != "broken_down"]
    om = script.outcome_analysis(rows, i)
    assert om["broken_down"]["n"] == 0
    assert om["broken_down"]["mean_creditor_reward"] is None


# ---------------------------------------------------------------------------
# 4. Cells and regression
# ---------------------------------------------------------------------------

def test_cell_analysis_groups_by_config_policy_and_debtor_type(script, loaded):
    i = list(script.W_REL_SWEEP).index(script.W_REL_TUNED)
    pc = script.cell_analysis(loaded.rows, i, include_cells=True)
    keys = {
        (c["config_hash"], c["policy_hash"], c["debtor_type"]) for c in pc["cells"]
    }
    assert len(keys) == pc["n_cells"] == len(pc["cells"])
    assert len({k[1] for k in keys}) == 2  # two policies
    assert len({k[2] for k in keys}) == 2  # two debtor types
    assert sum(c["n_records"] for c in pc["cells"]) == len(loaded.rows)
    for c in pc["cells"]:
        assert 0.0 <= c["settlement_rate"] <= 1.0
    assert pc["cell_size_min"] <= pc["cell_size_median"] <= pc["cell_size_max"]


def test_regression_r_squared_is_the_square_of_pearson_r(script, loaded):
    i = list(script.W_REL_SWEEP).index(script.W_REL_TUNED)
    reg = script.cell_analysis(loaded.rows, i, include_cells=False)["regression"]
    if reg["pearson_r"] is None:
        pytest.skip("fixture regression is degenerate")
    assert reg["r_squared"] == pytest.approx(reg["pearson_r"] ** 2)
    assert -1.0 <= reg["pearson_r"] <= 1.0


def test_ols_recovers_a_known_line(script):
    fit = script._ols([0.0, 0.25, 0.5, 0.75, 1.0], [0.2, 0.4, 0.6, 0.8, 1.0])
    assert fit["ols_slope"] == pytest.approx(0.8)
    assert fit["ols_intercept"] == pytest.approx(0.2)
    assert fit["pearson_r"] == pytest.approx(1.0)
    assert fit["r_squared"] == pytest.approx(1.0)


def test_ols_reports_degeneracy_rather_than_raising(script):
    fit = script._ols([0.5, 0.5, 0.5], [0.1, 0.2, 0.3])
    assert fit["pearson_r"] is None
    assert "degenerate_reason" in fit


# ---------------------------------------------------------------------------
# 5. Report assembly
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def fixture_report(script, temp_corpus, weights, tmp_path_factory):
    dev = script.load_corpus("development", temp_corpus["roots"], weights=weights)
    test = script.load_corpus("test", [temp_corpus["roots"][1]], weights=weights)
    return script.build_report(
        dev=dev,
        test=test,
        weights=weights,
        results_dir=tmp_path_factory.mktemp("results"),
        repo=_REPO,
        generated_utc="2026-08-31T00:00:00+00:00",
    )


def test_report_is_json_serialisable_and_has_every_block(script, fixture_report):
    text = json.dumps(fixture_report, indent=2)
    assert json.loads(text) == fixture_report
    assert fixture_report["cost_usd"] == 0.0
    assert fixture_report["api_calls"] == 0
    assert fixture_report["test_split_touched"] is False
    for key in ("decisions", "corpora", "asserted_versus_computed", "provenance"):
        assert key in fixture_report
    for corpus in ("development", "test", "pooled"):
        block = fixture_report["corpora"][corpus]
        for w in script.W_REL_SWEEP:
            w_block = block["by_w_rel"][str(float(w))]
            assert set(w_block) >= {
                "variance_decomposition",
                "policy_condition_cells",
                "outcome_means",
            }
        assert block["by_w_rel"][str(float(script.W_REL_TUNED))]["is_headline"]
    d = fixture_report["decisions"]
    assert "Shapley" in d["decomposition_method"]["rationale"]
    assert "ORDERING INDEPENDENT" in d["decomposition_method"]["rationale"]
    assert "rel = 0.0 when g is None" in d["examiner_not_ran_convention"]["convention"]


def test_pooled_counts_are_the_sum_of_the_two_corpora(script, fixture_report):
    dev = fixture_report["corpora"]["development"]["counts"]
    test = fixture_report["corpora"]["test"]["counts"]
    pooled = fixture_report["corpora"]["pooled"]["counts"]
    for key in ("files_scanned_total", "records_scored", "protocol_violations_excluded"):
        assert pooled[key] == dev[key] + test[key]


def test_asserted_block_quotes_the_comms_log_figures_unaltered(script, fixture_report):
    avc = fixture_report["asserted_versus_computed"]
    assert avc["development"]["share_percent_x1_base_settlement_vs_breakdown"][
        "asserted"
    ] == 88.2
    assert avc["development"]["pearson_r_settlement_rate_vs_mean_reward"][
        "asserted"
    ] == 0.982
    assert avc["development"]["n_records"]["asserted"] == 10148
    for row in avc["development"].values():
        assert set(row) == {
            "asserted",
            "computed",
            "tolerance",
            "matches_to_stated_tolerance",
        }


def test_report_is_deterministic_across_two_runs(script, temp_corpus, weights, tmp_path):
    def once():
        dev = script.load_corpus("development", temp_corpus["roots"], weights=weights)
        test = script.load_corpus("test", [temp_corpus["roots"][1]], weights=weights)
        r = script.build_report(
            dev=dev,
            test=test,
            weights=weights,
            results_dir=tmp_path,
            repo=_REPO,
            generated_utc="fixed",
        )
        return json.dumps(r, indent=2, sort_keys=False)

    assert once() == once()


def test_markdown_renders_and_uses_no_dashes_as_punctuation(script, fixture_report):
    md = script.render_markdown(fixture_report)
    assert md.startswith("# Settlement dominance")
    assert "—" not in md and "–" not in md
    assert "Shapley" in md
    assert "Asserted figures beside the computed ones" in md
    assert "Records behind every figure" in md


def test_script_source_carries_no_dashes_as_punctuation():
    source = (_REPO / "scripts" / "run_settlement_dominance.py").read_text()
    assert "—" not in source and "–" not in source


# ---------------------------------------------------------------------------
# 6. Seal discipline
# ---------------------------------------------------------------------------

def test_the_test_unlock_ledger_is_never_touched(
    script, monkeypatch, temp_corpus, weights, tmp_path
):
    """The loading and reporting path must not go anywhere near the seal.

    `splits._append_test_unlock_ledger` is the only writer of the ledger, and
    `splits.load_scenarios(split="test")` is the only caller of it. Both are
    booby-trapped here, and the real ledger's bytes are compared before and
    after.
    """
    import negotiation.splits as splits

    ledger = _REPO / "results" / "test_set_ledger.md"
    before = ledger.read_bytes() if ledger.exists() else None

    def _boom(*args, **kwargs):  # pragma: no cover - must never be reached
        raise AssertionError("the test unlock ledger was written to")

    def _boom_load(*args, **kwargs):  # pragma: no cover - must never be reached
        raise AssertionError("load_scenarios was called")

    monkeypatch.setattr(splits, "_append_test_unlock_ledger", _boom)
    monkeypatch.setattr(splits, "load_scenarios", _boom_load)

    dev = script.load_corpus("development", temp_corpus["roots"], weights=weights)
    test = script.load_corpus("test", [temp_corpus["roots"][1]], weights=weights)
    report = script.build_report(
        dev=dev,
        test=test,
        weights=weights,
        results_dir=tmp_path,
        repo=_REPO,
        generated_utc="fixed",
    )
    script.render_markdown(report)

    after = ledger.read_bytes() if ledger.exists() else None
    assert after == before


def test_script_never_imports_splits_or_calls_the_split_loader():
    """A source-level guard, so the seal cannot be crossed by a later edit.

    Checked on the parsed syntax tree rather than on raw text, because the
    script names both `splits.load_scenarios` and the ledger in prose, in the
    sentence that promises never to use them. Prose is not a call.
    """
    import ast

    path = _REPO / "scripts" / "run_settlement_dominance.py"
    source = path.read_text()
    tree = ast.parse(source, filename=str(path))

    forbidden_calls = {"load_scenarios", "_append_test_unlock_ledger"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert "splits" not in alias.name.split(".")
        if isinstance(node, ast.ImportFrom):
            module = node.module or ""
            assert "splits" not in module.split(".")
            for alias in node.names:
                assert alias.name != "splits"
        if isinstance(node, ast.Call):
            func = node.func
            name = getattr(func, "id", None) or getattr(func, "attr", None)
            assert name not in forbidden_calls

    # The ledger is named in the disclosure sentence and nowhere else; no line
    # that mentions it may also be a write.
    assert "test_set_ledger.md" in source
    for line in source.splitlines():
        if "test_set_ledger" in line:
            assert "write_text" not in line
            assert "open(" not in line


def test_module_imports_do_not_pull_in_the_splits_module(script):
    """Importing the script must not import negotiation.splits at all."""
    # The script is already imported by the fixture; assert on its own globals
    # rather than sys.modules, which other tests in the session may populate.
    assert not any(
        getattr(v, "__name__", "") == "negotiation.splits"
        for v in vars(script).values()
    )


# ---------------------------------------------------------------------------
# 7. End to end over the fixture corpus, through main()
# ---------------------------------------------------------------------------

def test_main_writes_valid_outputs_over_a_temp_results_dir(
    script, temp_corpus, tmp_path, weights_path, capsys
):
    results = tmp_path / "results"
    for name, source_root in zip(
        script.DEVELOPMENT_ROOTS + script.TEST_ROOTS,
        [temp_corpus["roots"][0], temp_corpus["roots"][1], temp_corpus["roots"][1]],
    ):
        target = results / name
        target.mkdir(parents=True, exist_ok=True)
        for path in source_root.glob("*/*/*.json"):
            dest = target / path.parent.parent.name / path.parent.name / path.name
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(path.read_text())

    rc = script.main(
        [
            "--results-dir",
            str(results),
            "--weights",
            str(weights_path),
            "--quiet",
        ]
    )
    assert rc == 0
    out_json = results / "settlement_dominance_report.json"
    out_md = results / "settlement_dominance_summary.md"
    assert out_json.exists() and out_md.exists()
    report = json.loads(out_json.read_text())
    assert report["report"] == "settlement_dominance"
    assert report["corpora"]["development"]["counts"]["records_scored"] > 0
    assert math.isfinite(
        report["corpora"]["development"]["by_w_rel"][str(float(script.W_REL_TUNED))][
            "variance_decomposition"
        ]["variance_creditor_reward"]
    )
    assert out_md.read_text().startswith("# Settlement dominance")
