import random

from negotiation.policy import (
    CREDITOR_INITIAL_PRIOR,
    CREDITOR_STATES,
    DEBTOR_STATES,
    DEFAULT_CREDITOR_PRIOR,
    FIXED_DEBTOR_V1_MATRIX,
    FIXED_DEBTOR_V1_VERSION,
    FIXED_DEBTOR_V2_MATRIX,
    FIXED_DEBTOR_V2_VERSION,
    apply_type_tilt,
    default_creditor_prior_logits,
    fixed_debtor_v1_logits,
    fixed_debtor_v2_logits,
    logits_to_matrix,
    matrix_to_logits,
    sample_next_state,
    sample_state_from_probs,
    uniform_debtor_logits,
)


def _rows_close(a, b, tol):
    for ra, rb in zip(a, b):
        assert len(ra) == len(rb)
        for x, y in zip(ra, rb):
            assert abs(x - y) < tol, f"|{x}-{y}| >= {tol}"


def test_c5_default_rows_sum_to_one():
    for row in DEFAULT_CREDITOR_PRIOR:
        assert abs(sum(row) - 1.0) < 1e-9


def test_softmax_reproduces_c5_prior_to_three_decimals():
    logits = matrix_to_logits(DEFAULT_CREDITOR_PRIOR)
    reconstructed = logits_to_matrix(logits)
    _rows_close(reconstructed, DEFAULT_CREDITOR_PRIOR, tol=5e-4)


def test_diagonal_logit_is_fixed_at_zero():
    logits = matrix_to_logits(DEFAULT_CREDITOR_PRIOR)
    for i, row in enumerate(logits):
        assert row[i] == 0.0


def test_fixed_debtor_v2_rows_sum_to_one():
    for row in FIXED_DEBTOR_V2_MATRIX:
        assert abs(sum(row) - 1.0) < 1e-9


def test_fixed_debtor_v2_logits_reproduce_matrix():
    m = logits_to_matrix(fixed_debtor_v2_logits())
    _rows_close(m, FIXED_DEBTOR_V2_MATRIX, tol=5e-4)


def test_fixed_debtor_v2_is_firmer_than_v1():
    # From the D2 opener, v2 keeps less mass soft (D1+D2) than v1.
    v1_soft = FIXED_DEBTOR_V1_MATRIX[1][0] + FIXED_DEBTOR_V1_MATRIX[1][1]
    v2_soft = FIXED_DEBTOR_V2_MATRIX[1][0] + FIXED_DEBTOR_V2_MATRIX[1][1]
    assert v2_soft < v1_soft
    assert FIXED_DEBTOR_V2_VERSION == "fixed-debtor-v2"


def test_creditor_initial_prior_excludes_s5_and_sums_to_one():
    assert abs(sum(CREDITOR_INITIAL_PRIOR) - 1.0) < 1e-9
    # Post-merge four-state world: S1 does not exist; S5 is excluded from the
    # opener support on realism grounds (court threat is escalated to, not
    # opened with).
    assert "S1" not in CREDITOR_STATES
    assert CREDITOR_INITIAL_PRIOR[CREDITOR_STATES.index("S5")] == 0.0


def test_sample_state_from_probs_never_returns_zero_mass_state():
    rng = random.Random("probe")
    draws = [sample_state_from_probs(CREDITOR_INITIAL_PRIOR, rng, CREDITOR_STATES) for _ in range(500)]
    assert set(draws) <= {"S2", "S3", "S4"}  # S5 carries zero opening mass
    # S2 is the modal opener (prior 0.55).
    assert draws.count("S2") > draws.count("S3") > 0


def test_uniform_debtor_logits_yield_uniform_distribution():
    m = logits_to_matrix(uniform_debtor_logits())
    for row in m:
        for p in row:
            assert abs(p - 0.2) < 1e-9


def test_type_tilts_keep_rows_stochastic():
    for t in ("cooperative", "staller", "distressed"):
        m = apply_type_tilt(DEFAULT_CREDITOR_PRIOR, t)
        for row in m:
            assert abs(sum(row) - 1.0) < 1e-9
            for p in row:
                assert p >= 0.0


def _idx(state: str) -> int:
    return CREDITOR_STATES.index(state)


def test_staller_tilt_raises_s5_mass_in_s3_row():
    r = _idx("S3")
    s5 = _idx("S5")
    default = DEFAULT_CREDITOR_PRIOR[r]
    staller = apply_type_tilt(DEFAULT_CREDITOR_PRIOR, "staller")[r]
    assert staller[s5] > default[s5]


def test_distressed_tilt_lowers_s5_mass_in_s5_row():
    r = _idx("S5")
    s5 = _idx("S5")
    default = DEFAULT_CREDITOR_PRIOR[r]
    distressed = apply_type_tilt(DEFAULT_CREDITOR_PRIOR, "distressed")[r]
    assert distressed[s5] < default[s5]


def test_cooperative_tilt_reduces_s3_and_s5_columns_in_s2_row():
    r = _idx("S2")
    default = DEFAULT_CREDITOR_PRIOR[r]
    coop = apply_type_tilt(DEFAULT_CREDITOR_PRIOR, "cooperative")[r]
    assert coop[_idx("S3")] <= default[_idx("S3")]
    assert coop[_idx("S5")] <= default[_idx("S5")]


def test_default_creditor_prior_logits_optionally_tilts():
    plain = default_creditor_prior_logits()
    coop = default_creditor_prior_logits("cooperative")
    assert plain != coop


def test_sampling_is_deterministic_under_seed():
    logits = matrix_to_logits(DEFAULT_CREDITOR_PRIOR)
    a = sample_next_state("S2", logits, random.Random(42), CREDITOR_STATES)
    b = sample_next_state("S2", logits, random.Random(42), CREDITOR_STATES)
    assert a == b


def test_sampling_covers_the_full_row_over_many_draws():
    logits = matrix_to_logits(DEFAULT_CREDITOR_PRIOR)
    rng = random.Random(0)
    seen = set()
    for _ in range(500):
        seen.add(sample_next_state("S2", logits, rng, CREDITOR_STATES))
    assert seen == set(CREDITOR_STATES)


def test_sample_from_uniform_debtor_hits_all_five_states():
    logits = uniform_debtor_logits()
    rng = random.Random(1)
    seen = set()
    for _ in range(200):
        seen.add(sample_next_state("D2", logits, rng, DEBTOR_STATES))
    assert seen == set(DEBTOR_STATES)


def test_fixed_debtor_v1_version_tag():
    assert FIXED_DEBTOR_V1_VERSION == "fixed-debtor-v1"


def test_fixed_debtor_v1_matrix_rows_sum_to_one():
    for row in FIXED_DEBTOR_V1_MATRIX:
        assert abs(sum(row) - 1.0) < 1e-9


def test_fixed_debtor_v1_softmax_reproduces_matrix():
    logits = fixed_debtor_v1_logits()
    reconstructed = logits_to_matrix(logits)
    _rows_close(reconstructed, FIXED_DEBTOR_V1_MATRIX, tol=5e-4)


def test_c3_revision_note_prior_matches_independent_literal():
    """Hard-codes the C3 revision-note table (docs/design/
    C3_Policy_Parameterisation.md) as an independent literal, separate from
    the in-code DEFAULT_CREDITOR_PRIOR constant, so a transposed or mistyped
    prior in policy.py cannot pass merely by round-tripping against itself
    (handoff Section 2.3).
    """
    # Rows in order S2, S3, S4, S5; columns in the same order.
    literal_prior = [
        [0.55, 0.20, 0.20, 0.05],  # from S2 Firm  (opener)
        [0.25, 0.30, 0.25, 0.20],  # from S3 Statutory
        [0.33, 0.12, 0.45, 0.10],  # from S4 Trading
        [0.10, 0.15, 0.30, 0.45],  # from S5 Legal
    ]
    assert DEFAULT_CREDITOR_PRIOR == literal_prior

    logits = matrix_to_logits(DEFAULT_CREDITOR_PRIOR)
    reconstructed = logits_to_matrix(logits)
    _rows_close(reconstructed, literal_prior, tol=5e-4)

    # Anti-transposition check: S4 -> S2 mass (0.33) is not the same as
    # S2 -> S4 mass (0.20); a transposed matrix would swap these.
    s2, s4 = _idx("S2"), _idx("S4")
    assert DEFAULT_CREDITOR_PRIOR[s4][s2] == 0.33
    assert DEFAULT_CREDITOR_PRIOR[s2][s4] == 0.20
    assert DEFAULT_CREDITOR_PRIOR[s4][s2] != DEFAULT_CREDITOR_PRIOR[s2][s4]

    assert CREDITOR_INITIAL_PRIOR == [0.55, 0.28, 0.17, 0.0]
    assert CREDITOR_INITIAL_PRIOR[CREDITOR_STATES.index("S5")] == 0.0
