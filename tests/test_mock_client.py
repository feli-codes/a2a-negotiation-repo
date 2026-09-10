from negotiation.hashing import config_hash, policy_hash
from negotiation.mock_client import run_mock_negotiation
from negotiation.schemas import ActionType, Resolution, StatutoryConcession


PH = policy_hash([[0.1] * 5] * 5, "frag-v1-milestone1")
CH = config_hash(
    negotiator_model_id="mock",
    examiner_model_id="mock",
    prompt_versions={"creditor": "0", "debtor": "0", "examiner": "0"},
    round_limit=6,
    reasoning_mode="off",
    debtor_policy_version="uniform",
    client_kind="mock",
)


def test_mock_negotiation_is_deterministic_on_seed(sample_scenario):
    a = run_mock_negotiation(scenario=sample_scenario, seed=42, policy_hash=PH, config_hash=CH)
    b = run_mock_negotiation(scenario=sample_scenario, seed=42, policy_hash=PH, config_hash=CH)
    assert a.model_dump_json() == b.model_dump_json()


def test_different_seeds_give_different_trajectories(sample_scenario):
    a = run_mock_negotiation(scenario=sample_scenario, seed=1, policy_hash=PH, config_hash=CH)
    b = run_mock_negotiation(scenario=sample_scenario, seed=2, policy_hash=PH, config_hash=CH)
    assert a.derived_outcomes != b.derived_outcomes or a.examiner != b.examiner


def test_creditor_opens_with_offer(sample_scenario):
    r = run_mock_negotiation(scenario=sample_scenario, seed=5, policy_hash=PH, config_hash=CH)
    first = r.transcript[0]
    assert first.role == "creditor"
    assert first.action.type == ActionType.OFFER
    assert first.action.proposed_days is not None


def test_settles_with_valid_terminal(sample_scenario):
    r = run_mock_negotiation(scenario=sample_scenario, seed=0, policy_hash=PH, config_hash=CH)
    assert r.derived_outcomes.resolution == Resolution.SETTLED
    assert r.derived_outcomes.agreed_days is not None
    assert 0.0 <= r.derived_outcomes.conceded_fraction <= 1.0
    last = r.transcript[-1]
    assert last.role == "debtor"
    assert last.action.type == ActionType.ACCEPT


def test_examiner_populated_when_requested(sample_scenario):
    r_on = run_mock_negotiation(
        scenario=sample_scenario, seed=3, policy_hash=PH, config_hash=CH, include_examiner=True
    )
    r_off = run_mock_negotiation(
        scenario=sample_scenario, seed=3, policy_hash=PH, config_hash=CH, include_examiner=False
    )
    assert r_on.examiner.ran is True
    assert r_on.examiner.relationship_damage in {1, 2, 3, 4, 5}
    assert r_off.examiner.ran is False
    assert r_off.examiner.relationship_damage is None


def test_mock_records_zero_cost(sample_scenario):
    r = run_mock_negotiation(scenario=sample_scenario, seed=9, policy_hash=PH, config_hash=CH)
    assert r.cost_usd == 0.0
    assert r.token_counts.input_tokens == 0
    assert r.token_counts.output_tokens == 0


def test_concession_choice_uses_full_alphabet(sample_scenario):
    seen = set()
    for seed in range(0, 30):
        r = run_mock_negotiation(scenario=sample_scenario, seed=seed, policy_hash=PH, config_hash=CH)
        # Creditor's third turn (index 2) carries the settled concession
        seen.add(r.transcript[2].action.statutory_concession)
    assert seen == set(StatutoryConcession)
