"""Tests for the policy-feature block (scripts/run_policy_features.py).

Zero cost, no API call. The linear algebra is tested on hand-computable
matrices so a failure names the step that broke rather than the whole
pipeline; the real corpus is exercised once, end to end, in the seal test.

The seal is asserted, not assumed: the end-to-end test monkeypatches both
`negotiation.splits._append_test_unlock_ledger` (the only writer of the
ledger) and `negotiation.splits.load_scenarios` (its only caller) to raise,
and compares the real ledger's bytes before and after.
"""

from __future__ import annotations

import importlib.util
import math
import sys
from pathlib import Path

import pytest

from negotiation.config import load_weights


_REPO = Path(__file__).resolve().parents[1]


def _load_script():
    """Import the analysis script by path (scripts/ is not a package)."""
    spec = importlib.util.spec_from_file_location(
        "run_policy_features", _REPO / "scripts" / "run_policy_features.py"
    )
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules["run_policy_features"] = module
    spec.loader.exec_module(module)
    return module


@pytest.fixture(scope="module")
def script():
    return _load_script()


@pytest.fixture(scope="module")
def weights(weights_path):
    return load_weights(weights_path)


# ===========================================================================
# B2: the linear algebra, on hand-computable cases
# ===========================================================================

IDENTITY = [
    [1.0, 0.0, 0.0, 0.0],
    [0.0, 1.0, 0.0, 0.0],
    [0.0, 0.0, 1.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
]
UNIFORM = [[0.25] * 4 for _ in range(4)]
#: Absorbing at S5, reached from S2 with probability 1/2 each turn.
HALF_TO_S5 = [
    [0.5, 0.0, 0.0, 0.5],
    [0.0, 1.0, 0.0, 0.0],
    [0.0, 0.0, 1.0, 0.0],
    [0.0, 0.0, 0.0, 1.0],
]

OPEN_S2 = [1.0, 0.0, 0.0, 0.0]
OPEN_S3 = [0.0, 1.0, 0.0, 0.0]


def test_distribution_path_length_and_first_step(script):
    """d_1 is the opener itself and there are exactly T vectors."""
    path = script.distribution_path(OPEN_S2, UNIFORM, horizon=8)
    assert len(path) == 8
    assert path[0] == pytest.approx(OPEN_S2)
    assert path[1] == pytest.approx([0.25] * 4)


def test_occupancy_of_identity_is_the_opener(script):
    """Under the identity the chain never moves, so o = rho exactly."""
    occ = script.occupancy(OPEN_S2, IDENTITY)
    assert occ == pytest.approx([1.0, 0.0, 0.0, 0.0])
    occ3 = script.occupancy(OPEN_S3, IDENTITY)
    assert occ3 == pytest.approx([0.0, 1.0, 0.0, 0.0])


def test_occupancy_of_uniform_is_one_opening_turn_plus_seven_uniform(script):
    """Uniform rows: d_1 = rho, then d_t = (1/4, 1/4, 1/4, 1/4) for t >= 2.

    So o(S2) = (1 + 7 * 0.25) / 8 = 0.34375 and every other state is
    (7 * 0.25) / 8 = 0.21875. Hand-computable, and it pins the convention
    that the opener counts as the first of the eight turns.
    """
    occ = script.occupancy(OPEN_S2, UNIFORM)
    assert occ[0] == pytest.approx(0.34375)
    assert occ[1] == pytest.approx(0.21875)
    assert occ[2] == pytest.approx(0.21875)
    assert occ[3] == pytest.approx(0.21875)
    assert sum(occ) == pytest.approx(1.0)


def test_occupancy_sums_to_one_for_any_stochastic_matrix(script):
    """Every d_t is a distribution, so the eight-turn average is one."""
    for matrix in (IDENTITY, UNIFORM, HALF_TO_S5):
        for opener in (OPEN_S2, OPEN_S3, [0.4, 0.35, 0.25, 0.0]):
            assert sum(script.occupancy(opener, matrix)) == pytest.approx(1.0)


def test_hitting_probability_is_zero_when_s5_is_unreachable(script):
    """The identity never leaves S2, so S5 is never hit."""
    assert script.hitting_probability(OPEN_S2, IDENTITY) == pytest.approx(0.0)


def test_hitting_probability_on_the_half_chain(script):
    """h = 1 - (1/2)^7 with seven transitions after the opening turn.

    Opening in S2, each of the seven subsequent steps leaves for S5 with
    probability one half and S5 absorbs, so the survival probability is
    (1/2)^7 = 1/128 and h = 127/128.
    """
    got = script.hitting_probability(OPEN_S2, HALF_TO_S5, horizon=8)
    assert got == pytest.approx(1.0 - 0.5 ** 7)


def test_hitting_probability_of_uniform(script):
    """Uniform: survival is (3/4)^7 after the opening turn."""
    got = script.hitting_probability(OPEN_S2, UNIFORM, horizon=8)
    assert got == pytest.approx(1.0 - 0.75 ** 7)


def test_row_entropy_endpoints(script):
    """Zero bits when deterministic, two bits when uniform over four."""
    assert script.row_entropy([1.0, 0.0, 0.0, 0.0]) == pytest.approx(0.0)
    assert script.row_entropy([0.25] * 4) == pytest.approx(2.0)
    assert script.row_entropy([0.5, 0.5, 0.0, 0.0]) == pytest.approx(1.0)


def test_total_variation(script):
    assert script.total_variation([1.0, 0.0], [1.0, 0.0]) == pytest.approx(0.0)
    assert script.total_variation([1.0, 0.0], [0.0, 1.0]) == pytest.approx(1.0)
    assert script.total_variation([0.5, 0.5], [0.25, 0.75]) == pytest.approx(0.25)


# ===========================================================================
# B3: the frontier identities, verified numerically
# ===========================================================================

def test_frontier_family_satisfies_the_closed_form(script):
    """o(S5) = 0.875m and p = m exactly for F10, F20 and F30.

    This is the implementation assertion of B3 restated as a unit test. It
    cannot fail on a correct implementation: every row of F(m) carries S5 mass
    m and the opener carries none, so d_1(S5) = 0 and d_t(S5) = m for
    t = 2 .. 8. Treated as a check on this code, never as evidence about the
    frontier.
    """
    from negotiation import frontier_policies as fp

    for label, m in (("F10", 0.10), ("F20", 0.20), ("F30", 0.30)):
        matrix, opener = fp.FRONTIER_POLICIES[label]
        occ = script.occupancy(opener, matrix)
        assert occ[3] == pytest.approx(0.875 * m, abs=1e-12)
        assert matrix[3][3] == pytest.approx(m, abs=1e-12)


def test_b3_assertion_block_reports_the_expected_ordering(script):
    """COOP < F10 < F20 < F30 on o(S5), with ESC above F30."""
    from negotiation import frontier_policies as fp
    from negotiation.encoding import prior_theta, unpack

    policies = dict(script.load_handset_coop_esc())
    for label in ("F10", "F20", "F30"):
        policies[label] = fp.FRONTIER_POLICIES[label]
    prior_matrix, prior_opener = unpack(prior_theta())
    prior = script.Policy(
        label="PRIOR",
        kind="prior",
        arm="prior",
        tuned_condition="",
        matrix=prior_matrix,
        opener=prior_opener,
        source="test",
    )
    features = {
        label: script.policy_features(
            script.Policy(
                label=label,
                kind="handset",
                arm="handset",
                tuned_condition="",
                matrix=[list(r) for r in matrix],
                opener=list(opener),
                source="test",
            ),
            prior,
        )
        for label, (matrix, opener) in policies.items()
    }
    block = script.b3_assertion(features)
    assert block["monotone_COOP_F10_F20_F30"] is True
    assert block["esc_above_f30"] is True
    assert block["all_closed_form_checks_passed"] is True
    assert "IMPLEMENTATION ASSERTION" in block["status"]


# ===========================================================================
# B1: stochasticity assertion
# ===========================================================================

def test_assert_stochastic_rejects_a_row_that_does_not_sum_to_one(script):
    bad = script.Policy(
        label="bad",
        kind="handset",
        arm="handset",
        tuned_condition="",
        matrix=[[0.5, 0.5, 0.0, 0.0], [0.25] * 4, [0.25] * 4, [0.25] * 4],
        opener=[1.0, 0.0, 0.0, 0.0],
        source="test",
    )
    bad.matrix[0][0] = 0.4  # row now sums to 0.9
    with pytest.raises(ValueError, match="row S2 sums to"):
        bad.assert_stochastic()


def test_assert_stochastic_rejects_s5_opener_mass(script):
    bad = script.Policy(
        label="bad",
        kind="handset",
        arm="handset",
        tuned_condition="",
        matrix=[[0.25] * 4 for _ in range(4)],
        opener=[0.5, 0.0, 0.0, 0.5],
        source="test",
    )
    with pytest.raises(ValueError, match="not a valid opening move"):
        bad.assert_stochastic()


# ===========================================================================
# B5: the enumeration
# ===========================================================================

LABELS_S = ("bo_s1", "bo_s2", "bo_s3")
LABELS_D = ("bo_d1", "bo_d2", "bo_d3")


def test_there_are_exactly_twenty_labellings_and_they_come_in_mirror_pairs(script):
    labellings = script.all_labellings(list(LABELS_S) + list(LABELS_D))
    assert len(labellings) == 20
    partitions = {frozenset(d) for _s, d in labellings}
    assert len(partitions) == 20
    # every partition's complement is also in the list, which is what makes
    # the two-sided floor 2/20 rather than 1/20
    all_labels = set(LABELS_S) | set(LABELS_D)
    for part in partitions:
        assert frozenset(all_labels - part) in partitions


def test_separation_detects_a_clean_split_and_its_direction(script):
    values = dict(zip(LABELS_S, (0.5, 0.6, 0.7))) | dict(
        zip(LABELS_D, (0.1, 0.2, 0.3))
    )
    sep = script.separation(values, LABELS_S, LABELS_D)
    assert sep["separates_completely"] is True
    assert sep["direction"] == "distressed-tuned lower"

    interleaved = dict(zip(LABELS_S, (0.1, 0.5, 0.9))) | dict(
        zip(LABELS_D, (0.2, 0.6, 0.8))
    )
    assert (
        script.separation(interleaved, LABELS_S, LABELS_D)["separates_completely"]
        is False
    )


def test_exact_p_reaches_the_two_floors_on_a_maximally_separated_feature(script):
    """The extreme labelling: one-sided 1/20, two-sided 2/20.

    The observed split takes the three smallest values as one arm, so its
    signed arm-mean difference is the largest of the twenty and its absolute
    difference is tied only with its own mirror.
    """
    values = dict(zip(LABELS_S, (0.5, 0.6, 0.7))) | dict(
        zip(LABELS_D, (0.1, 0.2, 0.3))
    )
    enum = script.enumerate_difference(values, LABELS_S, LABELS_D)
    assert enum["n_labellings"] == 20
    assert enum["p_exact_one_sided_observed_direction"] == pytest.approx(1 / 20)
    assert enum["p_exact_two_sided"] == pytest.approx(2 / 20)
    assert enum["observed_signed_difference"] == pytest.approx(0.4)


def test_exact_p_is_one_when_the_arms_have_the_same_mean(script):
    """A feature with no arm difference cannot be extreme."""
    values = dict(zip(LABELS_S, (0.1, 0.5, 0.9))) | dict(
        zip(LABELS_D, (0.1, 0.5, 0.9))
    )
    enum = script.enumerate_difference(values, LABELS_S, LABELS_D)
    assert enum["observed_signed_difference"] == pytest.approx(0.0)
    assert enum["p_exact_two_sided"] == pytest.approx(1.0)


def test_dispersion_ratio_and_its_exact_p(script):
    """A wide staller arm against a tight distressed one hits the 1/20 floor."""
    values = dict(zip(LABELS_S, (0.0, 0.5, 1.0))) | dict(
        zip(LABELS_D, (0.40, 0.41, 0.42))
    )
    disp = script.enumerate_dispersion(values, LABELS_S, LABELS_D)
    assert disp["staller_range"] == pytest.approx(1.0)
    assert disp["distressed_range"] == pytest.approx(0.02)
    assert disp["observed_ratio"] == pytest.approx(50.0)
    assert disp["p_exact_one_sided"] == pytest.approx(1 / 20)
    assert disp["distressed_range_at_most_half_staller"] is True


def test_bo_s1_placement_inside_and_outside(script):
    inside = {"bo_s1": 0.2, "bo_d1": 0.1, "bo_d2": 0.3, "bo_d3": 0.25}
    assert script.bo_s1_placement(inside)["inside_distressed_range"] is True
    above = {"bo_s1": 0.9, "bo_d1": 0.1, "bo_d2": 0.3, "bo_d3": 0.25}
    out = script.bo_s1_placement(above)
    assert out["inside_distressed_range"] is False
    assert out["position_if_outside"] == "above"


def test_spearman_matches_a_hand_computed_case(script):
    assert script.spearman([1, 2, 3], [1, 2, 3]) == pytest.approx(1.0)
    assert script.spearman([1, 2, 3], [3, 2, 1]) == pytest.approx(-1.0)
    assert script.spearman([1, 2, 3, 4], [1, 2, 4, 3]) == pytest.approx(0.8)


# ===========================================================================
# The figures
# ===========================================================================

def test_svgs_are_well_formed_and_nothing_escapes_the_canvas(script):
    """Both figures parse as XML and every element sits inside the viewBox."""
    import re
    import xml.etree.ElementTree as ET

    features = {
        lab: {spec.key: float(i + 1) / 10.0 for spec in script.FEATURES}
        for i, lab in enumerate(script.BO_SIX)
    }
    grid = script.build_grid_svg(features)
    ET.fromstring(grid)

    points = {
        cond: [
            script.Point("COOP [S3]", "diamond_filled", 0.0, 0.9, on_line=True),
            script.Point("F10 [S2]", "diamond_filled", 0.0875, 0.85, on_line=True),
            script.Point("ESC [S3]", "circle_hollow", 0.4448, 0.5),
            script.Point("bo_s1 [S3]", "circle_filled", 0.04, 0.91),
            script.Point("bo_d1 [S3]", "square_filled", 0.003, 0.90),
        ]
        for cond in ("staller", "distressed")
    }
    frontier = script.build_frontier_svg(points)
    ET.fromstring(frontier)

    for svg in (grid, frontier):
        width = int(re.search(r'width="(\d+)"', svg).group(1))
        height = int(re.search(r'height="(\d+)"', svg).group(1))
        coords_x = [
            float(v) for v in re.findall(r'(?:\bx|\bcx|\bx1|\bx2)="([-\d.]+)"', svg)
        ]
        coords_y = [
            float(v) for v in re.findall(r'(?:\by|\bcy|\by1|\by2)="([-\d.]+)"', svg)
        ]
        assert max(coords_x) <= width
        assert max(coords_y) <= height
        assert min(coords_x) >= 0.0
        assert min(coords_y) >= 0.0


def test_figures_are_byte_stable_across_two_builds(script):
    """The label packer is greedy and deterministic, so re-running is a no-op."""
    features = {
        lab: {spec.key: float(i + 1) / 10.0 for spec in script.FEATURES}
        for i, lab in enumerate(script.BO_SIX)
    }
    assert script.build_grid_svg(features) == script.build_grid_svg(features)


def test_marker_shapes_do_not_rely_on_colour(script):
    """Every shape is distinct in outline, and grey is never the only signal."""
    shapes = (
        "circle_filled",
        "square_filled",
        "circle_hollow",
        "diamond_filled",
        "triangle_small",
        "plus_small",
    )
    # circle/rect/polygon/line: four primitive kinds across six shapes, and
    # the two circles differ in radius and fill, so no two shapes render
    # identically once the colour is stripped.
    rendered = {script._marker_svg(s, 100.0, 100.0) for s in shapes}
    assert len(rendered) == len(shapes)
    monochrome = {r.replace(script._GREY, script._INK) for r in rendered}
    assert len(monochrome) == len(shapes)


# ===========================================================================
# The real corpus, end to end, with the seal trapped
# ===========================================================================

def test_real_corpus_end_to_end_never_touches_the_seal(script, weights, monkeypatch):
    """The whole pipeline, with the only two paths to the ledger trapped.

    `splits._append_test_unlock_ledger` is the only writer of
    results/test_set_ledger.md and `splits.load_scenarios` is its only caller.
    Both raise here, and the ledger's bytes are compared before and after.
    """
    from negotiation import splits

    ledger = _REPO / "results" / "test_set_ledger.md"
    before = ledger.read_bytes() if ledger.exists() else None

    def _boom(*args, **kwargs):
        raise AssertionError("the test unlock ledger was written to")

    def _boom_load(*args, **kwargs):
        raise AssertionError("load_scenarios was called")

    monkeypatch.setattr(splits, "_append_test_unlock_ledger", _boom)
    monkeypatch.setattr(splits, "load_scenarios", _boom_load)

    report, panels = script.build_report(_REPO / "results", weights)

    after = ledger.read_bytes() if ledger.exists() else None
    assert after == before, "the unlock ledger changed"
    assert report["checks"]["split_membership"]["ledger_written"] is False
    assert report["checks"]["split_membership"]["all_in_test_split"] is True
    assert report["test_split_touched"] is False
    assert report["cost_usd"] == 0.0
    assert report["api_calls"] == 0

    # B1: seventeen policies, every row and opener a distribution.
    assert len(report["policies"]) == 17
    for label, block in report["policies"].items():
        for row in block["matrix"]:
            assert sum(row) == pytest.approx(1.0, abs=1e-9)
        assert sum(block["opener"]) == pytest.approx(1.0, abs=1e-9)
        assert block["opener"][3] == 0.0

    # B3: the implementation assertion holds.
    assert report["b3_assertion"]["monotone_COOP_F10_F20_F30"] is True
    assert report["b3_assertion"]["esc_above_f30"] is True
    assert report["b3_assertion"]["all_closed_form_checks_passed"] is True

    # The register cross-check found no disagreement.
    reg = report["checks"]["register_cross_check"]
    assert reg["n_reward_mismatches"] == 0
    assert reg["n_violation_disagreements"] == 0
    assert reg["n_cells_matched"] > 0

    # Both panels carry every point the plan named, and the seed tags are the
    # ones the provenance block declares.
    for condition in ("staller", "distressed"):
        labels = {r["label"] for r in report["frontier_points"][condition]}
        assert {"COOP", "F10", "F20", "F30", "ESC"} <= labels
        assert set(script.BO_SIX) <= labels
        for row in report["frontier_points"][condition]:
            expected = [1, 2] if row["label"] in ("F10", "F20", "F30") else [1, 2, 3]
            assert row["seeds"] == expected
    staller_labels = {r["label"] for r in report["frontier_points"]["staller"]}
    assert set(script.CMAES_STALLER) <= staller_labels
    distressed_labels = {r["label"] for r in report["frontier_points"]["distressed"]}
    assert not (set(script.CMAES_STALLER) & distressed_labels)

    # B5 covers every feature, and the enumeration is over twenty labellings.
    per_feature = report["arm_analysis"]["per_feature"]
    assert set(per_feature) == set(script.FEATURE_KEYS)
    for key, block in per_feature.items():
        assert block["enumeration_difference"]["n_labellings"] == 20
        assert block["enumeration_difference"]["p_exact_two_sided"] >= 2 / 20
        assert block["dispersion"]["p_exact_one_sided"] >= 1 / 20

    # No verdict is written anywhere.
    assert "NONE" in report["verdict"]

    # Realised states came from the stored field for all six winners.
    realised = report["realised_state_frequencies"]["per_policy"]
    assert set(realised) == set(script.BO_SIX)
    for label, block in realised.items():
        assert block["n_creditor_turns"] > 0
        assert sum(block["turn_share_by_state"].values()) == pytest.approx(1.0)

    # The markdown renders and carries the floor statement exactly once.
    md = script.render_markdown(report)
    assert md.count("The attainable floor is 1/20 = 0.05") == 1
    assert "NO VERDICT" in md
    assert "F(m)[i] = [(1-m)*COOP[i][0]" in md


def test_persistence_separates_the_two_arms_on_the_real_corpus(script, weights):
    """A regression pin on the headline number, not a claim about it.

    If the decoding or the enumeration ever changes, this fails loudly rather
    than quietly reporting a different p. The verdict remains the human's.
    """
    report, _panels = script.build_report(_REPO / "results", weights)
    p_block = report["arm_analysis"]["per_feature"]["p_persistence"]
    assert p_block["separation"]["separates_completely"] is True
    assert p_block["separation"]["direction"] == "distressed-tuned lower"
    assert p_block["enumeration_difference"]["p_exact_two_sided"] == pytest.approx(0.10)
    assert p_block["enumeration_difference"][
        "p_exact_one_sided_observed_direction"
    ] == pytest.approx(0.05)

    o_block = report["arm_analysis"]["per_feature"]["o_S5"]
    assert o_block["separation"]["separates_completely"] is False
    assert o_block["bo_s1_placement"]["inside_distressed_range"] is True

    bvc = report["bo_vs_cmaes_staller_only"]["per_feature"]
    for key in ("o_S5", "h_hitting", "p_persistence", "o_S3"):
        assert bvc[key]["separates_completely"] is True
        assert bvc[key]["direction"] == "BO lower"
