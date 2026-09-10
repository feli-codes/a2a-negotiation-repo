"""Tests for scripts/run_item3_weight_sweep.py.

Zero tokens, zero cost, zero API calls: the script under test is a pure
re-scoring of cached records and cannot make a network call.

Two layers of test.

Unit, always run: the decomposition is an algebraic identity and is proved as
one, on synthetic side summaries, to machine precision, under all three
weighting forms; the masking rule; the weight-invariance guard, exercised by
handing it rows that violate the invariance and asserting it refuses.

Integration, skipped when the sealed test-evaluation cache is absent from the
checkout: the reproduction of the design layer's ad hoc output
(analysis/item3.txt) row by row, the cross-check against the pinned cell
register, determinism, and the seal.

The seal. The script must never call `splits.load_scenarios(split="test")`,
which appends a line to results/test_set_ledger.md. Two independent checks:
`negotiation.splits.load_scenarios` is monkeypatched to explode on any call,
and the ledger file's bytes and mtime are compared before and after a full run.
"""

from __future__ import annotations

import importlib.util
import json
import random
import sys
from pathlib import Path

import pytest


_REPO = Path(__file__).resolve().parents[1]
CACHE = _REPO / "results" / "test_eval_cache"
S3_REPORT = _REPO / "results" / "test_eval_real_s3_report.json"
REGISTER = _REPO / "results" / "matched_cells_register.json"
LEDGER = _REPO / "results" / "test_set_ledger.md"
ITEM3_TXT = (
    _REPO.parent / "analysis" / "item3.txt"
)

real_corpus = pytest.mark.skipif(
    not (CACHE.exists() and S3_REPORT.exists() and REGISTER.exists()),
    reason="the sealed test-evaluation cache is not present in this checkout",
)


def _load_driver():
    """Import the runner by path (scripts/ is not a package)."""
    spec = importlib.util.spec_from_file_location(
        "run_item3_weight_sweep", _REPO / "scripts" / "run_item3_weight_sweep.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["run_item3_weight_sweep"] = module
    spec.loader.exec_module(module)
    return module


DRIVER = _load_driver()


# ===========================================================================
# The decomposition identity, on synthetic data
# ===========================================================================

def _u(r: float, u_set: float, u_uns: float) -> float:
    return r * u_set + (1.0 - r) * u_uns


@pytest.mark.parametrize("weighting", DRIVER.WEIGHTINGS)
def test_the_decomposition_is_an_exact_identity(weighting: str):
    """closing + terms == the paired difference, to 1e-12, on random inputs.

    The point of the test is that the split is algebra and not a fit: no
    tolerance beyond float noise is allowed, at any settlement rate, at any
    conditional mean, under any of the three cross-term weightings.
    """
    rng = random.Random(20260902)
    for _ in range(2000):
        r_a = rng.uniform(0.0, 1.0)
        r_b = rng.uniform(0.0, 1.0)
        set_a = rng.uniform(-2.0, 2.0)
        uns_a = rng.uniform(-2.0, 2.0)
        set_b = rng.uniform(-2.0, 2.0)
        uns_b = rng.uniform(-2.0, 2.0)
        d = DRIVER.decompose(
            r_a=r_a, u_set_a=set_a, u_uns_a=uns_a,
            r_b=r_b, u_set_b=set_b, u_uns_b=uns_b,
            weighting=weighting,
        )
        expected_total = _u(r_a, set_a, uns_a) - _u(r_b, set_b, uns_b)
        assert abs(d.total - expected_total) <= 1e-12
        assert abs(d.total - d.closing - d.terms) <= 1e-12
        assert abs(d.residual) <= 1e-12
        assert abs(d.terms - d.terms_settled - d.terms_unsettled) <= 1e-12
        assert d.delta_settlement_rate == pytest.approx(r_a - r_b)


def test_every_weighting_gives_the_same_total_but_a_different_split():
    """The three forms are three exact splits of one number, not three answers."""
    kw = dict(r_a=0.8, u_set_a=0.9, u_uns_a=0.1, r_b=0.5, u_set_b=0.7, u_uns_b=0.2)
    ds = {w: DRIVER.decompose(**kw, weighting=w) for w in DRIVER.WEIGHTINGS}
    totals = [d.total for d in ds.values()]
    assert max(totals) - min(totals) <= 1e-15
    closings = [d.closing for d in ds.values()]
    assert max(closings) - min(closings) > 1e-6


def test_a_pure_closing_effect_puts_everything_in_the_closing_channel():
    """Identical conditional means on both sides: only the rate can move U."""
    d = DRIVER.decompose(
        r_a=0.9, u_set_a=0.95, u_uns_a=0.10,
        r_b=0.6, u_set_b=0.95, u_uns_b=0.10,
    )
    assert d.terms == pytest.approx(0.0, abs=1e-15)
    assert d.closing == pytest.approx(d.total, abs=1e-15)
    assert d.closing_share == pytest.approx(1.0)
    assert d.value_of_a_lost_deal == pytest.approx(0.85)


def test_a_pure_terms_effect_puts_everything_in_the_terms_channel():
    d = DRIVER.decompose(
        r_a=0.7, u_set_a=0.95, u_uns_a=0.10,
        r_b=0.7, u_set_b=0.90, u_uns_b=0.10,
    )
    assert d.closing == pytest.approx(0.0, abs=1e-15)
    assert d.terms == pytest.approx(d.total, abs=1e-15)


def test_decompose_refuses_a_conditional_mean_it_actually_needs():
    with pytest.raises(DRIVER.Item3Error):
        DRIVER.decompose(
            r_a=0.8, u_set_a=0.9, u_uns_a=None,
            r_b=0.5, u_set_b=0.7, u_uns_b=0.2,
        )
    with pytest.raises(DRIVER.Item3Error):
        DRIVER.decompose(
            r_a=0.8, u_set_a=None, u_uns_a=0.1,
            r_b=0.5, u_set_b=0.7, u_uns_b=0.2,
        )


def test_decompose_allows_a_conditional_mean_whose_coefficient_is_zero():
    """Both sides settled everything: the unsettled mean does not exist and is
    not needed, because dr is zero and (1 - r_bar) is zero."""
    d = DRIVER.decompose(
        r_a=1.0, u_set_a=0.9, u_uns_a=None,
        r_b=1.0, u_set_b=0.8, u_uns_b=None,
    )
    assert d.closing == pytest.approx(0.0)
    assert d.total == pytest.approx(0.1)


def test_decompose_rejects_a_rate_outside_the_unit_interval():
    with pytest.raises(DRIVER.Item3Error):
        DRIVER.decompose(
            r_a=1.2, u_set_a=0.9, u_uns_a=0.1,
            r_b=0.5, u_set_b=0.7, u_uns_b=0.2,
        )


def test_decompose_rejects_an_unknown_weighting():
    with pytest.raises(DRIVER.Item3Error):
        DRIVER.decompose(
            r_a=0.8, u_set_a=0.9, u_uns_a=0.1,
            r_b=0.5, u_set_b=0.7, u_uns_b=0.2,
            weighting="midpointish",
        )


# ===========================================================================
# The masking rule
# ===========================================================================

def test_the_closing_share_is_suppressed_on_a_near_zero_denominator():
    thr = DRIVER.CLOSING_SHARE_MIN_DENOMINATOR
    assert thr == 0.02
    for total in (0.0, 0.0001, -0.0131, 0.019999):
        assert (
            DRIVER.closing_share_reported(total, -0.013) == DRIVER.CLOSING_SHARE_MASK
        )
    assert DRIVER.closing_share_reported(0.02, 0.01) == pytest.approx(0.5)
    assert DRIVER.closing_share_reported(-0.0585, -0.0599) == pytest.approx(
        -0.0599 / -0.0585
    )


def test_the_mask_string_says_why():
    assert "denominator" in DRIVER.CLOSING_SHARE_MASK


# ===========================================================================
# The weight-invariance guard
# ===========================================================================

def _fake_row(**over):
    row = {
        "condition": "staller",
        "adversary": "br_x",
        "register_variant": "variant_1",
        "w_rel": 0.0,
        "delta_settlement_pp_fixed_minus_br": -1.0,
        "delta_debtor_utility_cell_pooled": -0.01,
        "delta_debtor_utility_seed_averaged": -0.01,
        "settlement_rate_fixed": 0.87,
        "settlement_rate_br": 0.88,
    }
    row.update(over)
    return row


def test_weight_invariance_passes_on_genuinely_invariant_rows():
    rows = [_fake_row(w_rel=w) for w in DRIVER.W_REL_VALUES]
    checks = DRIVER.check_weight_invariance(rows)
    assert checks
    assert all(c["identical"] for c in checks)
    assert {c["field"] for c in checks} == {
        "delta_settlement_pp_fixed_minus_br",
        "delta_debtor_utility_cell_pooled",
        "delta_debtor_utility_seed_averaged",
        "settlement_rate_fixed",
        "settlement_rate_br",
    }


@pytest.mark.parametrize(
    "field",
    ["delta_settlement_pp_fixed_minus_br", "delta_debtor_utility_cell_pooled"],
)
def test_weight_invariance_refuses_a_row_family_that_drifts(field: str):
    rows = [_fake_row(w_rel=w) for w in DRIVER.W_REL_VALUES]
    rows[-1][field] = rows[-1][field] + 1e-6
    with pytest.raises(DRIVER.Item3Error) as exc:
        DRIVER.check_weight_invariance(rows)
    assert field in str(exc.value)


# ===========================================================================
# Integration: the real cached corpus
# ===========================================================================

@pytest.fixture(scope="module")
def payload(tmp_path_factory):
    out = tmp_path_factory.mktemp("item3")
    return DRIVER.run(
        results_dir=_REPO / "results",
        out_dir=out,
        weights_path=_REPO / "config" / "weights.json",
    )


@real_corpus
def test_the_item3_txt_file_the_reproduction_targets_is_present():
    """The reproduction target is a read-only file outside the repo."""
    assert ITEM3_TXT.exists(), f"expected the ad hoc output at {ITEM3_TXT}"
    text = ITEM3_TXT.read_text()
    for label in ("br_s1", "br_s2", "br_d1", "br_d2"):
        assert label in text


@real_corpus
@pytest.mark.parametrize("adversary", sorted(DRIVER.ITEM3_TXT_EXPECTED))
def test_the_ad_hoc_item3_output_reproduces_row_by_row(payload, adversary: str):
    """Every quoted figure of analysis/item3.txt, to four decimals.

    The source was computed at w_rel 0.30, seeds {1,2,3}, CELL POOLED, with the
    violation-flagged records reclassified and scored (register variant 3).
    """
    val = payload["validation"]["item3_txt"]
    row = next(
        r
        for r in val["per_weighting"][DRIVER.PROMOTED_WEIGHTING]["rows"]
        if r["adversary"] == adversary
    )
    for name, f in row["fields"].items():
        assert f["matches"], (
            f"{adversary}.{name}: item3.txt says {f['expected']}, recomputed "
            f"{f['recomputed']!r}"
        )


@real_corpus
def test_the_symmetric_midpoint_form_is_the_one_that_reproduces(payload):
    val = payload["validation"]["item3_txt"]
    assert val["weightings_that_reproduce"] == ["symmetric"]
    assert val["promoted_weighting"] == "symmetric"
    assert val["promoted_weighting_reproduces"] is True
    assert val["side_columns_reproduce"] is True


@real_corpus
def test_the_pinned_cell_register_is_reproduced(payload):
    """This script's matching and scoring must BE the register's, not resemble it."""
    reg = payload["validation"]["register"]
    assert reg["all_match"] is True
    assert reg["n_records_pinned"] == 2294
    assert reg["n_violations_pinned"] == 5
    variants = {c["register_variant"]: c for c in reg["checks"]}
    assert set(variants) == {"variant_1", "variant_3"}
    assert variants["variant_1"]["fields"]["n_cells_side_a"]["register"] == 53
    assert variants["variant_3"]["fields"]["n_cells_side_a"]["register"] == 54


@real_corpus
def test_the_matching_puts_the_disputed_cell_where_the_register_puts_it(payload):
    note = next(
        m
        for m in payload["matching"]
        if m["condition"] == "staller" and m["adversary"] == "br_s1"
    )
    assert note["n_grid_cells"] == 54
    assert note["n_kept_variant_1"] == 53
    assert note["variant_3_applies"] is True
    assert [d["cell"] for d in note["dropped"]] == [["ukb2b_103", 2]]
    for other in ("br_s2", "br_d1", "br_d2"):
        m = next(m for m in payload["matching"] if m["adversary"] == other)
        assert m["variant_3_applies"] is False
        assert m["n_kept_variant_1"] == m["n_grid_cells"]


@real_corpus
def test_the_sensitivity_block_exists_only_for_br_s1(payload):
    """The superseded variant 3 rows touch br_s1 and nothing else."""
    sensitivity = {
        (r["condition"], r["adversary"])
        for r in payload["rows"]
        if r["register_variant"] == "variant_3"
    }
    assert sensitivity == {("staller", "br_s1")}
    assert all(
        r["role"]
        == (
            "primary"
            if r["register_variant"] == "variant_1"
            else "superseded_sensitivity"
        )
        for r in payload["rows"]
    )
    assert len(payload["rows"]) == 5 * len(DRIVER.W_REL_VALUES)


@real_corpus
def test_the_provenance_names_the_register_the_seeds_and_the_exclusion_ruling(payload):
    prov = payload["provenance"]
    assert prov["cell_register"]["file"] == "results/matched_cells_register.json"
    assert prov["cell_register"]["variants_used"]["primary"] == (
        DRIVER.REGISTER_VARIANT_1
    )
    assert prov["cell_register"]["variants_used"][
        "superseded_sensitivity_br_s1_only"
    ] == (DRIVER.REGISTER_VARIANT_3)
    assert prov["seeds"] == [1, 2, 3]
    assert "AVERAGED WITHIN A SCENARIO" in prov["seed_convention"]
    ruling = prov["exclusion_ruling"]
    assert ruling["status"] == "RULED 2026-09-02: VARIANT 1 IS FINAL"
    assert ruling["recorded_in"] == "DEVIATIONS.md D7"
    assert "VARIANT 1 IS FINAL" in ruling["what"]
    assert "br_s1" in ruling["effect_on_the_figures"]
    assert prov["api_calls"] == 0


@real_corpus
def test_the_expectations_are_recorded_before_the_numbers(payload):
    recorded = payload["expectations_recorded_before_the_numbers"]
    assert [e["id"] for e in recorded] == ["E1", "E2", "E3", "E4"]
    evaluated = payload["expectations_evaluated"]
    assert [e["id"] for e in evaluated] == ["E1", "E2", "E3", "E4"]
    for rec, ev in zip(recorded, evaluated):
        assert ev["text"] == rec["text"]
        assert isinstance(ev["met"], bool)
        assert ev["criterion"]


@real_corpus
def test_the_summary_records_the_expectations_ahead_of_the_sweep(payload):
    text = DRIVER.render_summary(payload)
    assert text.index("Expectations, recorded before the numbers") < text.index(
        "## The sweep"
    )
    assert "RULED 2026-09-02: VARIANT 1 IS FINAL" in text
    assert "SUPERSEDED SENSITIVITY, retained for the record" in text
    for e in DRIVER.EXPECTATIONS:
        assert e["text"] in text


@real_corpus
def test_the_weight_invariant_columns_really_do_not_move(payload):
    """The self-check the brief demands, asserted again from the outside."""
    families: dict[tuple, list] = {}
    for r in payload["rows"]:
        families.setdefault(
            (r["condition"], r["adversary"], r["register_variant"]), []
        ).append(r)
    assert len(families) == 5
    for family, group in families.items():
        assert sorted(r["w_rel"] for r in group) == sorted(DRIVER.W_REL_VALUES)
        for field in (
            "delta_settlement_pp_fixed_minus_br",
            "delta_debtor_utility_cell_pooled",
            "delta_debtor_utility_seed_averaged",
            "settlement_rate_fixed",
            "settlement_rate_br",
            "n_matched_cells",
            "n_cells_both_settled",
        ):
            values = {r[field] for r in group}
            assert len(values) == 1, f"{family}.{field} moved across w_rel"


@real_corpus
def test_the_decomposition_is_exact_on_every_real_row(payload):
    for r in payload["rows"]:
        assert abs(r["decomposition_residual"]) <= 1e-12
        assert r["closing_channel"] + r["terms_channel"] == pytest.approx(
            r["delta_creditor_reward_cell_pooled"], abs=1e-12
        )


@real_corpus
def test_the_masking_rule_is_applied_to_the_real_rows(payload):
    masked = [r for r in payload["rows"] if r["closing_share_masked"]]
    assert masked, "br_s1 sits inside the masking band and must be suppressed"
    for r in payload["rows"]:
        near_zero = abs(r["delta_creditor_reward_cell_pooled"]) < 0.02
        assert r["closing_share_masked"] is near_zero
        if near_zero:
            assert r["closing_share"] == DRIVER.CLOSING_SHARE_MASK
        else:
            assert isinstance(r["closing_share"], float)
    assert all(r["adversary"] == "br_s1" for r in masked)


@real_corpus
def test_the_scored_cells_agree_with_the_pre_registered_scorer(payload):
    checks = [c for c in payload["scorer_cross_checks"] if c["applicable"]]
    assert len(checks) == 8
    for c in checks:
        assert c["max_abs_difference"] <= 1e-12


@real_corpus
def test_the_run_is_deterministic(tmp_path):
    """Two runs, byte-identical but for the wall clock."""
    a = DRIVER.run(
        results_dir=_REPO / "results",
        out_dir=tmp_path / "a",
        weights_path=_REPO / "config" / "weights.json",
    )
    b = DRIVER.run(
        results_dir=_REPO / "results",
        out_dir=tmp_path / "b",
        weights_path=_REPO / "config" / "weights.json",
    )
    for p in (a, b):
        p["provenance"].pop("generated_utc")
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)

    def _md(d: Path) -> str:
        text = (d / "item3_weight_sweep_summary.md").read_text()
        return "\n".join(
            line for line in text.splitlines() if "generated" not in line.lower()
        )

    assert _md(tmp_path / "a") == _md(tmp_path / "b")


# ===========================================================================
# The seal
# ===========================================================================

def test_the_driver_imported_no_route_to_the_ledgered_split_reader():
    """A structural check, so a future edit cannot reintroduce the path quietly.

    The driver's own namespace is inspected rather than its text: the module
    docstring legitimately names `load_scenarios(split="test")` and the ledger
    in order to say that it never touches them, so a substring search over the
    source would be a test of prose. What matters is that no such callable is
    bound in the module and that `negotiation.splits` was never imported into
    it.
    """
    assert not hasattr(DRIVER, "load_scenarios")
    assert not hasattr(DRIVER, "splits")
    assert not hasattr(DRIVER, "load_split_assignment")
    assert not hasattr(DRIVER, "test_scenario_strata")
    assert "negotiation.splits" not in {
        getattr(v, "__module__", None) for v in vars(DRIVER).values()
    }


@real_corpus
def test_a_full_run_never_calls_load_scenarios_and_leaves_the_ledger_untouched(
    tmp_path, monkeypatch
):
    import negotiation.splits as splits

    def _boom(*args, **kwargs):  # pragma: no cover - the point is that it never runs
        raise AssertionError(
            "run_item3_weight_sweep called splits.load_scenarios; that path "
            "appends a line to results/test_set_ledger.md and must never be "
            "reached from an analysis over cached records"
        )

    monkeypatch.setattr(splits, "load_scenarios", _boom)

    before_bytes = LEDGER.read_bytes() if LEDGER.exists() else None
    before_mtime = LEDGER.stat().st_mtime_ns if LEDGER.exists() else None

    DRIVER.run(
        results_dir=_REPO / "results",
        out_dir=tmp_path / "sealed",
        weights_path=_REPO / "config" / "weights.json",
    )

    after_bytes = LEDGER.read_bytes() if LEDGER.exists() else None
    after_mtime = LEDGER.stat().st_mtime_ns if LEDGER.exists() else None
    assert after_bytes == before_bytes, "the sealed-split ledger was written to"
    assert after_mtime == before_mtime, "the sealed-split ledger was touched"


@real_corpus
def test_the_run_writes_only_its_two_declared_outputs(tmp_path):
    out = tmp_path / "only"
    DRIVER.run(
        results_dir=_REPO / "results",
        out_dir=out,
        weights_path=_REPO / "config" / "weights.json",
    )
    assert sorted(p.name for p in out.iterdir()) == [
        "item3_weight_sweep.json",
        "item3_weight_sweep_summary.md",
    ]


@real_corpus
def test_the_cli_runs_and_reports(tmp_path, capsys):
    rc = DRIVER.main(["--out-dir", str(tmp_path / "cli")])
    assert rc == 0
    out = capsys.readouterr().out
    assert "item3.txt reproduction: OK" in out
    assert "register cross-check: OK" in out
