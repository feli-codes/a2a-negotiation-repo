from negotiation.config import load_weights, with_w_rel  # noqa: F401


def test_load_weights_reads_all_reward_terms(weights_path):
    w = load_weights(weights_path)
    assert w.schema_version == 1
    assert set(w.creditor.a_t_by_size) == {"micro", "small", "medium"}
    assert w.creditor.a_c == 0.10
    assert w.creditor.w_rel_sweep == [0.0, 0.15, 0.3, 0.6]
    assert w.creditor.w_rel_central == 0.3
    assert set(w.debtor.b_t_by_type) == {"cooperative", "staller", "distressed"}
    assert w.debtor.b_c == 0.10
    # Canonical ability vocabulary since the 2026-07-30 coverage fix.
    assert set(w.debtor.p_ccj_by_ability) == {
        "healthy",
        "temporary_disruption",
        "serious_strain",
        "near_insolvency",
    }
    assert w.horizon.d_max_days == 365
    assert set(w.batna_court_days) == {"cooperative", "staller", "distressed"}


def test_with_w_rel_does_not_mutate_source(weights_path):
    w = load_weights(weights_path)
    w2 = with_w_rel(w, 0.6)
    assert w.creditor.w_rel is None
    assert w2.creditor.w_rel == 0.6


def test_weights_are_stamped_preregistered(weights_path):
    # Signed by Felicia on 30 July 2026 and stamped before the first paid
    # tuning run; the version string and status are frozen from that point.
    w = load_weights(weights_path)
    assert w.status == "preregistered"
    assert w.weights_version == "preregistered-2026-07-30"
