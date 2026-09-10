from negotiation.cache import NegotiationCache
from negotiation.cost import CostLogger
from negotiation.mock_client import MockClient
from negotiation.pilot import (
    PILOT_SEEDS,
    PILOT_PER_TYPE,
    build_pilot_config,
    build_report,
    default_pilot_scenarios,
    excerpt_for_review,
    pick_pilot_scenarios,
    run_pilot,
)
from negotiation.policy import FIXED_DEBTOR_V1_VERSION
from negotiation.splits import load_scenarios


def test_pick_pilot_scenarios_deterministic():
    train = load_scenarios("train")
    a = pick_pilot_scenarios(train)
    b = pick_pilot_scenarios(train)
    assert [r["scenario_id"] for r in a] == [r["scenario_id"] for r in b]


def test_pick_pilot_scenarios_two_per_type_types_correct():
    train = load_scenarios("train")
    picked = pick_pilot_scenarios(train)
    assert len(picked) == PILOT_PER_TYPE * 2  # staller + distressed
    types = [r["debtor_type"] for r in picked]
    assert types.count("staller") == PILOT_PER_TYPE
    assert types.count("distressed") == PILOT_PER_TYPE


def test_pick_pilot_scenarios_bands_are_distinct_within_type():
    """Per the 2026-07-23 design answer on edge 6: within each debtor
    type the two picked scenarios must come from distinct
    invoice_size_bands, so the pilot exercises persona templating across
    cell values.
    """
    train = load_scenarios("train")
    picked = pick_pilot_scenarios(train)
    by_type: dict[str, list[str]] = {"staller": [], "distressed": []}
    for r in picked:
        by_type[r["debtor_type"]].append(r["invoice_size_band"])
    for t, bands in by_type.items():
        assert len(set(bands)) == len(bands), (
            f"{t} picks share a band: {bands}"
        )


def test_default_pilot_scenarios_returns_four():
    assert len(default_pilot_scenarios()) == 4


def test_build_pilot_config_pins_fixed_debtor_v1_and_examiner_off():
    cfg = build_pilot_config()
    assert cfg.debtor_policy_version == FIXED_DEBTOR_V1_VERSION
    assert cfg.examiner_enabled is False
    assert cfg.reasoning_mode == "off"
    assert cfg.negotiator_model_id == "claude-haiku-4-5-20251001"


def test_run_pilot_against_mock_produces_20_records(tmp_path):
    cache = NegotiationCache(tmp_path / "cache")
    logger = CostLogger(
        ledger_path=tmp_path / "cost.jsonl",
        totals_path=tmp_path / "totals.json",
        run_cap_usd=10.0,
    )
    records, report = run_pilot(
        creditor_client_factory=MockClient,
        debtor_client_factory=MockClient,
        cache=cache,
        cost_logger=logger,
    )
    assert len(records) == 20
    assert report["n_negotiations"] == 20
    assert report["n_turns"] == report["n_turn_attempts"]  # zero retries on mock happy path
    assert report["n_guard_retries"] == 0
    assert report["parse_rate"] == 1.0
    assert report["protocol_violation_rate"] == 0.0
    # Mock is free, so batch-adjusted and raw both zero.
    assert report["per_negotiation_cost_raw_usd"] == 0.0
    assert report["per_negotiation_cost_batch_adjusted_usd"] == 0.0
    assert report["cache_hit_rate"] == 0.0


def test_run_pilot_writes_to_cache(tmp_path):
    cache = NegotiationCache(tmp_path / "cache")
    records, _ = run_pilot(
        creditor_client_factory=MockClient,
        debtor_client_factory=MockClient,
        cache=cache,
    )
    for r in records:
        loaded = cache.read(r.config_hash, r.policy_hash, r.scenario_id, r.seed)
        assert loaded == r


def test_seed_and_scenario_count_match_expected():
    assert len(PILOT_SEEDS) == 5
    assert PILOT_PER_TYPE == 2
    # 4 scenarios (2 staller + 2 distressed) x 5 seeds = 20 records
    assert len(PILOT_SEEDS) * PILOT_PER_TYPE * 2 == 20


def test_excerpt_for_review_shape():
    from negotiation.orchestrator import run_negotiation
    from negotiation.policy import (
        default_creditor_prior_logits,
        fixed_debtor_v1_logits,
    )

    train = load_scenarios("train")
    scenario = train[0]
    cfg = build_pilot_config()
    record = run_negotiation(
        scenario=scenario,
        seed=1,
        creditor_client=MockClient(),
        debtor_client=MockClient(),
        creditor_logits=default_creditor_prior_logits(),
        debtor_logits=fixed_debtor_v1_logits(),
        config=cfg,
    )
    text = excerpt_for_review(record)
    assert scenario["scenario_id"] in text
    assert "resolution=" in text
    assert "[creditor:S2]" in text


def test_build_report_uses_logger_totals(tmp_path):
    """report.total_cost_usd should come from the CostLogger even when
    record.cost_usd is zero.
    """
    logger = CostLogger(
        ledger_path=tmp_path / "cost.jsonl",
        totals_path=tmp_path / "totals.json",
    )
    logger.log_call(
        model_id="mock",
        input_tokens=100,
        output_tokens=50,
        cached_input_tokens=200,
        negotiation_id="test",
    )
    report = build_report([], cost_logger=logger)
    assert report["total_cost_usd"] == logger.run_total_usd
    assert report["cache_hit_rate"] == logger.cache_hit_rate
