"""Tests for the wave-wise Batch API execution path (batch_exec.py).

Mock-first: every test runs at zero cost. The real backend is exercised against
a fake batches API object (create / retrieve / results / cancel stubs); no test
touches the network.

The load-bearing test is the first one: in mock mode a batched evaluation must
produce byte-identical cached records and identical scores to the sequential
path for the same inputs. Everything else in the tuning loop (the reward, the
optimiser, the reported unit cost) is downstream of that equivalence.
"""

from __future__ import annotations

import json

import pytest

from negotiation.batch_exec import (
    AnthropicWaveBackend,
    BatchExecutor,
    MockWaveBackend,
    NegotiationCell,
)
from negotiation.anthropic_client import AnthropicClient
from negotiation.cache import NegotiationCache
from negotiation.config import load_weights
from negotiation.cost import CostLogger, SpendCapExceeded
from negotiation.encoding import prior_theta
from negotiation.mock_client import MockClient
from negotiation.objective import (
    TierPlan,
    build_tier_plan,
    evaluate_policies_batched,
    evaluate_policy,
)
from negotiation.orchestrator import OrchestrationConfig
from negotiation.schemas import ExaminerScore, Resolution
from negotiation.splits import load_scenarios


DEBTOR_TYPE = "staller"


# ---------------------------------------------------------------------------
# Fixtures (mirroring test_objective.py so the two suites stay comparable)
# ---------------------------------------------------------------------------

@pytest.fixture(scope="module")
def train_scenarios() -> list[dict]:
    return load_scenarios("train")


@pytest.fixture(scope="module")
def scenarios_by_id(train_scenarios: list[dict]) -> dict[str, dict]:
    return {r["scenario_id"]: r for r in train_scenarios}


@pytest.fixture()
def small_plan(train_scenarios: list[dict]) -> TierPlan:
    return build_tier_plan(
        debtor_type=DEBTOR_TYPE,
        train_pool=train_scenarios,
        rng_seed=20260730,
        n_screen_scenarios=3,
        n_confirm_scenarios=5,
        screen_seeds=(1, 2),
        confirm_seeds=(1, 2, 3),
    )


@pytest.fixture()
def weights(weights_path):
    return load_weights(weights_path)


@pytest.fixture()
def orch_base() -> OrchestrationConfig:
    return OrchestrationConfig(max_rounds=8)


def _mock_backend(**kwargs) -> MockWaveBackend:
    return MockWaveBackend(
        creditor_client=MockClient(), debtor_client=MockClient(), **kwargs
    )


# ---------------------------------------------------------------------------
# The correctness property: batched == sequential, byte for byte
# ---------------------------------------------------------------------------

def test_batched_evaluation_matches_sequential_records_and_scores(
    tmp_path, small_plan, scenarios_by_id, weights, orch_base
):
    """Same inputs through the two paths must give the same cached records.

    Both directions matter. The scores must match, because the optimiser
    trajectory is a function of them; and the records must match byte for byte,
    because they are keyed by (scenario_id, seed, policy_hash, config_hash) and
    a batched run must be able to resume a sequentially generated cache (and
    vice versa) without paying twice.
    """
    theta_a = prior_theta()
    theta_b = list(theta_a)
    theta_b[0] += 1.5  # a genuinely different candidate

    seq_cache = NegotiationCache(tmp_path / "sequential")
    bat_cache = NegotiationCache(tmp_path / "batched")

    sequential = [
        evaluate_policy(
            theta=theta,
            tier="screen",
            plan=small_plan,
            scenarios_by_id=scenarios_by_id,
            weights=weights,
            cache=seq_cache,
            orch_config_base=orch_base,
            creditor_client_factory=MockClient,
            debtor_client_factory=MockClient,
            examiner=None,
        )
        for theta in (theta_a, theta_b)
    ]
    batched = evaluate_policies_batched(
        thetas=[theta_a, theta_b],
        tier="screen",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=bat_cache,
        orch_config_base=orch_base,
        backend=_mock_backend(),
        examiner=None,
    )

    assert len(batched) == 2
    for seq, bat in zip(sequential, batched):
        assert bat.policy_hash == seq.policy_hash
        assert bat.config_hash == seq.config_hash
        assert bat.per_cell_ids == seq.per_cell_ids
        assert bat.per_cell_rewards == seq.per_cell_rewards
        assert bat.mean_creditor_reward == seq.mean_creditor_reward
        assert bat.cells_evaluated == seq.cells_evaluated
        assert bat.cache_hits == 0 == seq.cache_hits

    n_compared = 0
    for result in sequential:
        for scenario_id, seed in result.per_cell_ids:
            a = seq_cache.read(result.config_hash, result.policy_hash, scenario_id, seed)
            b = bat_cache.read(result.config_hash, result.policy_hash, scenario_id, seed)
            assert a is not None and b is not None
            assert b.model_dump_json(indent=2) == a.model_dump_json(indent=2)
            n_compared += 1
    assert n_compared == 2 * len(small_plan.screen_cells())


def test_batched_and_sequential_caches_are_interchangeable(
    tmp_path, small_plan, scenarios_by_id, weights, orch_base
):
    """A cache warmed by one path is a pure cache hit for the other.

    This is the operational form of the equivalence: the sequential probes and
    the batched tuning run share one cache namespace, so a mismatch anywhere in
    the hash construction would silently re-pay for every cell.
    """
    cache = NegotiationCache(tmp_path / "shared")
    theta = prior_theta()
    common = dict(
        tier="screen",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=cache,
        orch_config_base=orch_base,
        examiner=None,
    )
    seq = evaluate_policy(
        theta=theta,
        creditor_client_factory=MockClient,
        debtor_client_factory=MockClient,
        **common,
    )
    backend = _mock_backend()
    bat = evaluate_policies_batched(thetas=[theta], backend=backend, **common)[0]

    assert bat.cache_hits == bat.cells_evaluated
    assert backend.waves_resolved == 0  # nothing was batched at all
    assert bat.mean_creditor_reward == seq.mean_creditor_reward


def test_batched_confirm_reuses_screen_records(
    tmp_path, small_plan, scenarios_by_id, weights, orch_base
):
    """The seed-superset saving survives the batched path: only the top-up pays."""
    cache = NegotiationCache(tmp_path / "cache")
    theta = prior_theta()
    common = dict(
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=cache,
        orch_config_base=orch_base,
        examiner=None,
    )
    evaluate_policies_batched(
        thetas=[theta], tier="screen", backend=_mock_backend(), **common
    )
    confirm = evaluate_policies_batched(
        thetas=[theta], tier="confirm", backend=_mock_backend(), **common
    )[0]
    assert confirm.cache_hits == len(small_plan.screen_cells())
    assert confirm.cells_evaluated == len(small_plan.confirm_cells())


def test_duplicate_candidates_generate_each_cell_once(
    tmp_path, small_plan, scenarios_by_id, weights, orch_base
):
    """Two identical thetas in one call share one generation, not two.

    Identical thetas hash to one policy_hash, so generating both would write the
    same record twice concurrently and pay twice for it.
    """
    theta = prior_theta()
    backend = _mock_backend()
    results = evaluate_policies_batched(
        thetas=[theta, list(theta)],
        tier="screen",
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=NegotiationCache(tmp_path / "cache"),
        orch_config_base=orch_base,
        backend=backend,
        examiner=None,
    )
    n_cells = len(small_plan.screen_cells())
    assert results[0].mean_creditor_reward == results[1].mean_creditor_reward
    # The opening wave is one call per distinct negotiation, so exactly n_cells.
    assert backend.wave_sizes[0] == n_cells


# ---------------------------------------------------------------------------
# Wave formation
# ---------------------------------------------------------------------------

class _RecordingBackend:
    """Wraps the mock backend and records the shape of every wave."""

    def __init__(self):
        self._inner = _mock_backend()
        self.is_mock = True
        self.model_id = self._inner.model_id
        self.waves: list[list[tuple[str, int]]] = []

    def resolve_wave(self, calls):
        self.waves.append([(c.cell_key, c.turn_index) for c in calls])
        return self._inner.resolve_wave(calls)


def _cells(plan: TierPlan, scenarios_by_id: dict, n: int) -> list[NegotiationCell]:
    from negotiation.encoding import unpack_to_logits_and_opener
    from negotiation.policy import fixed_debtor_v2_logits

    creditor_logits, opener = unpack_to_logits_and_opener(prior_theta())
    cfg = OrchestrationConfig(max_rounds=8, creditor_initial_prior=list(opener))
    out = []
    for scenario_id, seed in plan.screen_cells()[:n]:
        key = f"{scenario_id}|s{seed}"
        out.append(
            NegotiationCell(
                key=key,
                scenario=scenarios_by_id[scenario_id],
                seed=seed,
                creditor_logits=creditor_logits,
                debtor_logits=fixed_debtor_v2_logits(),
                config=cfg,
                negotiation_id=f"test-{key}",
            )
        )
    return out


def test_every_pending_call_lands_in_one_wave(small_plan, scenarios_by_id):
    """A wave holds exactly one pending call per live negotiation, and the next
    wave forms only after the previous one has been distributed."""
    cells = _cells(small_plan, scenarios_by_id, 6)
    backend = _RecordingBackend()
    result = BatchExecutor(backend=backend).run(cells)

    assert result.ok
    assert len(result.records) == len(cells)
    assert backend.waves, "no wave was formed"

    # The opening wave carries every negotiation's first creditor turn.
    assert len(backend.waves[0]) == len(cells)
    assert {turn for _, turn in backend.waves[0]} == {0}

    seen_turn: dict[str, int] = {}
    for wave_index, wave in enumerate(backend.waves):
        keys = [key for key, _ in wave]
        # One call per negotiation per wave: no negotiation is ever two turns
        # ahead of the batch it is riding in.
        assert len(keys) == len(set(keys))
        for key, turn in wave:
            if key in seen_turn:
                # A cell can only appear again after its previous call was
                # resolved, so its turn index must have advanced (the mock never
                # triggers a guard retry, which would repeat a turn index).
                assert turn > seen_turn[key], (
                    f"cell {key} reappeared at turn {turn} in wave {wave_index} "
                    f"without advancing past {seen_turn[key]}"
                )
            seen_turn[key] = turn
        if wave_index:
            # Negotiations only ever leave the pool, so waves never widen.
            assert len(wave) <= len(backend.waves[wave_index - 1])
            assert set(keys) <= {k for k, _ in backend.waves[wave_index - 1]}

    assert result.n_calls == sum(len(w) for w in backend.waves)
    assert result.wave_sizes == [len(w) for w in backend.waves]


def test_terminated_negotiation_leaves_the_pool(small_plan, scenarios_by_id):
    """Cohorts narrow as negotiations finish; the run ends when the pool empties."""
    cells = _cells(small_plan, scenarios_by_id, 6)
    backend = _RecordingBackend()
    result = BatchExecutor(backend=backend).run(cells)
    assert result.wave_sizes[-1] <= result.wave_sizes[0]
    # Every record is a real terminal outcome, not an abandoned negotiation.
    for record in result.records.values():
        assert record.derived_outcomes.resolution in set(Resolution)
        assert record.transcript


def test_max_concurrent_caps_wave_width(small_plan, scenarios_by_id):
    cells = _cells(small_plan, scenarios_by_id, 6)
    backend = _RecordingBackend()
    result = BatchExecutor(backend=backend, max_concurrent=2).run(cells)
    assert result.ok
    assert len(result.records) == len(cells)
    assert max(len(w) for w in backend.waves) <= 2


def test_on_complete_is_called_once_per_negotiation(small_plan, scenarios_by_id):
    cells = _cells(small_plan, scenarios_by_id, 4)
    seen: list[str] = []
    result = BatchExecutor(
        backend=_mock_backend(), on_complete=lambda key, record: seen.append(key)
    ).run(cells)
    assert result.ok
    assert sorted(seen) == sorted(c.key for c in cells)


# ---------------------------------------------------------------------------
# Fake Batches API (real backend, no network)
# ---------------------------------------------------------------------------

class _FakeUsage:
    def __init__(self, input_tokens=100, output_tokens=40, cache_read=0, cache_write=0):
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.cache_read_input_tokens = cache_read
        self.cache_creation_input_tokens = cache_write


class _FakeBlock:
    def __init__(self, type_, name=None, input=None):
        self.type = type_
        self.name = name
        self.input = input


class _FakeMessage:
    def __init__(self, *, malformed: bool = False, usage=None, action=None):
        if malformed:
            self.content = [_FakeBlock("text")]
        else:
            self.content = [
                _FakeBlock(
                    "tool_use",
                    name="negotiate_turn",
                    input={
                        "message": "We would like this settled promptly.",
                        "action": action or {"type": "offer", "proposed_days": 60},
                    },
                )
            ]
        self.usage = usage or _FakeUsage()


def _scripted_message(params, *, usage=None) -> _FakeMessage:
    """A canned but protocol-valid turn, derived from the request itself.

    Offers until an offer is on the table and the dialogue has grown, then
    accepts, so every negotiation settles in three calls. Settling (rather than
    timing out) is deliberate: it keeps these transport tests off the
    breakdown-path reward, whose weights table does not currently cover every
    ability band in the frozen benchmark (see the note in the session report).
    """
    messages = params["messages"]
    standing_offer = "STANDING OFFER" in messages[-1]["content"]
    if standing_offer and len(messages) >= 3:
        return _FakeMessage(action={"type": "accept"}, usage=usage)
    return _FakeMessage(action={"type": "offer", "proposed_days": 60}, usage=usage)


class _Succeeded:
    type = "succeeded"

    def __init__(self, message):
        self.message = message


class _Errored:
    type = "errored"

    def __init__(self, error_type="server_error"):
        self.error = type("_Err", (), {"type": error_type})()


class _Expired:
    type = "expired"


class _Item:
    def __init__(self, custom_id, result):
        self.custom_id = custom_id
        self.result = result


class _FakeBatchHandle:
    def __init__(self, batch_id, processing_status="ended"):
        self.id = batch_id
        self.processing_status = processing_status


class _FakeBatches:
    """Minimal stand-in for `client.messages.batches`.

    `responder(custom_id, params, submission_index) -> result object` decides
    per item what the batch returns, so a test can script an errored item, an
    expired item, or malformed content.
    """

    def __init__(self, responder=None, statuses=None):
        self._responder = responder or (
            lambda custom_id, params, submission: _Succeeded(_scripted_message(params))
        )
        self._statuses = list(statuses or [])
        self.creates: list[list[dict]] = []
        self.cancelled: list[str] = []
        self._store: dict[str, tuple[list[dict], int]] = {}
        self._n = 0
        self.retrieve_calls = 0

    def create(self, requests):
        self._n += 1
        batch_id = f"msgbatch_{self._n}"
        reqs = [dict(r) for r in requests]
        self.creates.append(reqs)
        self._store[batch_id] = (reqs, self._n)
        return _FakeBatchHandle(batch_id, "in_progress")

    def retrieve(self, batch_id):
        self.retrieve_calls += 1
        if self._statuses:
            return _FakeBatchHandle(batch_id, self._statuses.pop(0))
        return _FakeBatchHandle(batch_id, "ended")

    def results(self, batch_id):
        reqs, submission = self._store[batch_id]
        for req in reqs:
            yield _Item(
                req["custom_id"],
                self._responder(req["custom_id"], req["params"], submission),
            )

    def cancel(self, batch_id):
        self.cancelled.append(batch_id)
        return _FakeBatchHandle(batch_id, "canceling")


class _FakeExaminer:
    """Stands in for the Gemini examiner in real-mode tests."""

    model_id = "gemini-2.5-flash"

    def __init__(self):
        self.cost_logger = object()  # non-None: the real-mode guard requires it
        self.calls = 0

    def score(self, transcript):
        self.calls += 1
        return ExaminerScore(
            ran=True,
            relationship_damage=2,
            deception_flag=None,
            rubric_version="examiner-rel-v2",
        )


def _real_client() -> AnthropicClient:
    # `client=` injects a stub SDK; the batches resource is passed separately,
    # so nothing here can reach the network.
    return AnthropicClient(
        api_key="unused",
        model_id="claude-haiku-4-5-20251001",
        max_rounds=2,
        client=object(),
    )


def _real_backend(batches, cost_logger=None, **kwargs) -> AnthropicWaveBackend:
    return AnthropicWaveBackend(
        client=_real_client(),
        batches=batches,
        cost_logger=cost_logger,
        poll_interval_s=0.0,
        sleep=lambda _s: None,
        **kwargs,
    )


def _run_real(
    *,
    batches,
    plan,
    scenarios_by_id,
    weights,
    cache,
    cost_logger=None,
    thetas=None,
    max_rounds=2,
    **backend_kwargs,
):
    backend = _real_backend(batches, cost_logger, **backend_kwargs)
    return (
        evaluate_policies_batched(
            thetas=thetas or [prior_theta()],
            tier="screen",
            plan=plan,
            scenarios_by_id=scenarios_by_id,
            weights=weights,
            cache=cache,
            orch_config_base=OrchestrationConfig(max_rounds=max_rounds),
            backend=backend,
            examiner=_FakeExaminer(),
        ),
        backend,
    )


# ---------------------------------------------------------------------------
# Real backend: request shape
# ---------------------------------------------------------------------------

def test_real_backend_request_shape_preserves_caching_and_model(
    tmp_path, small_plan, scenarios_by_id, weights
):
    """Batch requests must be byte-equivalent to the immediate path's.

    Specifically the R1 accumulating-prefix `cache_control` breakpoint, which is
    a 34 percent cost difference and is exactly the sort of thing a duplicated
    request builder silently drops.
    """
    batches = _FakeBatches()
    results, _ = _run_real(
        batches=batches,
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=NegotiationCache(tmp_path / "cache"),
    )
    assert results[0].cells_evaluated == len(small_plan.screen_cells())
    assert batches.creates

    with_history = 0
    for submission in batches.creates:
        custom_ids = [r["custom_id"] for r in submission]
        assert len(custom_ids) == len(set(custom_ids))  # unique within the batch
        for request in submission:
            params = request["params"]
            assert params["model"] == "claude-haiku-4-5-20251001"
            assert params["max_tokens"] == 1024
            # Cached, byte-stable role block.
            assert params["system"][0]["cache_control"] == {"type": "ephemeral"}
            # Forced tool call, so the output is always parseable.
            assert params["tools"][0]["name"] == "negotiate_turn"
            assert params["tool_choice"] == {
                "type": "tool",
                "name": "negotiate_turn",
            }
            # The state fragment is the last thing the model sees.
            assert params["messages"][-1]["role"] == "user"
            assert "FOR THIS TURN:" in params["messages"][-1]["content"]
            breakpoints = [
                m
                for m in params["messages"]
                if isinstance(m["content"], list)
                and any(
                    b.get("cache_control") == {"type": "ephemeral"}
                    for b in m["content"]
                )
            ]
            if len(params["messages"]) > 2:
                # From the second turn on, the accumulating role-plus-history
                # prefix carries the breakpoint.
                assert breakpoints, "R1 cache breakpoint missing from a batch request"
                with_history += 1
    assert with_history, "no multi-turn request was submitted"


def test_real_backend_logs_every_call_at_batch_pricing(
    tmp_path, small_plan, scenarios_by_id, weights
):
    """Per-call logging is mandatory on real calls, and the batch tier is half price."""
    ledger = tmp_path / "cost_log.jsonl"
    cost_logger = CostLogger(
        ledger_path=ledger,
        totals_path=tmp_path / "spend_totals.json",
        run_cap_usd=100.0,
        phase_a_cap_usd=1000.0,
    )
    batches = _FakeBatches()
    _run_real(
        batches=batches,
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=NegotiationCache(tmp_path / "cache"),
        cost_logger=cost_logger,
    )
    entries = [json.loads(l) for l in ledger.read_text().splitlines() if l.strip()]
    n_submitted = sum(len(c) for c in batches.creates)
    assert len(entries) == n_submitted
    assert all(e["batch"] is True for e in entries)
    assert all(e["negotiation_id"].startswith("bo-staller-") for e in entries)
    # Every negotiation id is candidate-scoped, so the unit-cost denominator is
    # the number of negotiations and not the number of (scenario, seed) cells.
    assert len({e["negotiation_id"] for e in entries}) == len(
        small_plan.screen_cells()
    )
    # Batch pricing is exactly half the immediate price for the same usage.
    immediate = cost_logger.compute_cost_usd(
        "claude-haiku-4-5-20251001", 100, 40, 0, 0, batch=False
    )
    assert entries[0]["cost_usd"] == pytest.approx(immediate * 0.5)
    assert cost_logger.run_total_usd == pytest.approx(len(entries) * immediate * 0.5)


def test_malformed_batch_output_is_classified_as_a_guard_violation(
    tmp_path, small_plan, scenarios_by_id, weights
):
    """A batch item with no tool call must drive the orchestrator's retry path.

    Not a bespoke batch-side error path: the negotiation is re-prompted with the
    corrective note and the retry is counted, exactly as on the immediate path.
    """
    state = {"malformed_done": False}

    def responder(custom_id, params, submission):
        # Exactly one malformed response, on the very first item.
        if not state["malformed_done"]:
            state["malformed_done"] = True
            return _Succeeded(_FakeMessage(malformed=True))
        return _Succeeded(_scripted_message(params))

    cache = NegotiationCache(tmp_path / "cache")
    results, _ = _run_real(
        batches=_FakeBatches(responder),
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=cache,
    )
    result = results[0]
    retries = 0
    for scenario_id, seed in result.per_cell_ids:
        record = cache.read(result.config_hash, result.policy_hash, scenario_id, seed)
        assert record is not None
        # The malformed item did not abort the negotiation.
        assert record.derived_outcomes.resolution != Resolution.PROTOCOL_VIOLATION
        retries += record.derived_outcomes.guard_retries
    assert retries == 1


# ---------------------------------------------------------------------------
# Real backend: item-level retry
# ---------------------------------------------------------------------------

def test_errored_item_is_resubmitted_and_recovers(
    tmp_path, small_plan, scenarios_by_id, weights
):
    failed_once = set()

    def responder(custom_id, params, submission):
        key = (submission, custom_id)
        if custom_id.endswith("i0") and key[0] == 1 and custom_id not in failed_once:
            failed_once.add(custom_id)
            return _Errored("server_error")
        return _Succeeded(_scripted_message(params))

    batches = _FakeBatches(responder)
    results, _ = _run_real(
        batches=batches,
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=NegotiationCache(tmp_path / "cache"),
    )
    assert results[0].cells_evaluated == len(small_plan.screen_cells())
    # The failed item was resubmitted on its own, in a follow-up batch.
    assert any(len(c) == 1 for c in batches.creates)
    assert failed_once


def test_expired_item_is_retried(tmp_path, small_plan, scenarios_by_id, weights):
    expired = set()

    def responder(custom_id, params, submission):
        if submission == 1 and custom_id not in expired:
            expired.add(custom_id)
            return _Expired()
        return _Succeeded(_scripted_message(params))

    batches = _FakeBatches(responder)
    results, _ = _run_real(
        batches=batches,
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=NegotiationCache(tmp_path / "cache"),
    )
    assert results[0].cells_evaluated == len(small_plan.screen_cells())
    assert expired


def test_permanently_failing_item_fails_the_tier_loudly(
    tmp_path, small_plan, scenarios_by_id, weights
):
    """A cell that never returns must not be quietly dropped from the average."""

    def responder(custom_id, params, submission):
        if custom_id.endswith("i0"):
            return _Errored("server_error")
        return _Succeeded(_scripted_message(params))

    with pytest.raises(RuntimeError, match="cannot be scored on a partial cohort"):
        _run_real(
            batches=_FakeBatches(responder),
            plan=small_plan,
            scenarios_by_id=scenarios_by_id,
            weights=weights,
            cache=NegotiationCache(tmp_path / "cache"),
            max_item_retries=1,
        )


def test_invalid_request_item_is_not_retried(
    tmp_path, small_plan, scenarios_by_id, weights
):
    """An invalid_request is a permanent defect: resubmitting burns budget."""
    doomed: dict[str, str] = {}
    attempts = {"count": 0}

    def responder(custom_id, params, submission):
        # Pin one item (the first ever seen) as permanently invalid, so the
        # count below measures resubmissions of that item and not one failure
        # per wave.
        doomed.setdefault("custom_id", custom_id)
        if custom_id == doomed["custom_id"]:
            attempts["count"] += 1
            return _Errored("invalid_request")
        return _Succeeded(_scripted_message(params))

    with pytest.raises(RuntimeError, match="partial cohort"):
        _run_real(
            batches=_FakeBatches(responder),
            plan=small_plan,
            scenarios_by_id=scenarios_by_id,
            weights=weights,
            cache=NegotiationCache(tmp_path / "cache"),
            max_item_retries=2,
        )
    assert attempts["count"] == 1


# ---------------------------------------------------------------------------
# Spend caps
# ---------------------------------------------------------------------------

def test_spend_cap_refuses_mid_run_and_leaves_a_resumable_state(
    tmp_path, small_plan, scenarios_by_id, weights
):
    """A cap must stop the run loudly, with the cache and ledger consistent.

    The pre-submission check is the enforcement point, so the refusal happens
    before a wave is submitted; nothing is half-paid, and raising the cap and
    re-running completes the same work and produces the same scores.
    """
    cache = NegotiationCache(tmp_path / "cache")
    ledger = tmp_path / "cost_log.jsonl"
    totals = tmp_path / "spend_totals.json"
    # Each call costs 0.01 USD at batch pricing (20k input tokens on Haiku).
    usage = _FakeUsage(input_tokens=20_000, output_tokens=0)

    def responder(custom_id, params, submission):
        return _Succeeded(_scripted_message(params, usage=usage))

    tight = CostLogger(
        ledger_path=ledger,
        totals_path=totals,
        run_cap_usd=0.05,
        phase_a_cap_usd=1000.0,
    )
    with pytest.raises(SpendCapExceeded, match="refusing to submit a wave"):
        _run_real(
            batches=_FakeBatches(responder),
            plan=small_plan,
            scenarios_by_id=scenarios_by_id,
            weights=weights,
            cache=cache,
            cost_logger=tight,
        )

    # The spend that did happen is on the ledger, and no partial record leaked
    # into the cache (records are written only when a negotiation completes).
    entries = [json.loads(l) for l in ledger.read_text().splitlines() if l.strip()]
    assert entries and all(e["batch"] is True for e in entries)
    assert tight.run_total_usd > 0
    assert list(cache.iter_records()) == []

    # Raise the cap: the run completes and the cache is populated.
    generous = CostLogger(
        ledger_path=ledger, totals_path=totals, run_cap_usd=100.0, phase_a_cap_usd=1000.0
    )
    results, _ = _run_real(
        batches=_FakeBatches(responder),
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=cache,
        cost_logger=generous,
    )
    assert results[0].cells_evaluated == len(small_plan.screen_cells())
    assert len(list(cache.iter_records())) == len(small_plan.screen_cells())


def test_realised_cost_is_always_recorded_even_past_the_cap(tmp_path):
    """Tokens already spent must reach the ledger; the gate is on NEW work.

    Refusing to record an already-billed batch would understate Phase A spend,
    which is the one number the whole budget discipline rests on.
    """
    logger = CostLogger(
        ledger_path=tmp_path / "cost_log.jsonl",
        totals_path=tmp_path / "spend_totals.json",
        run_cap_usd=0.001,
        phase_a_cap_usd=1000.0,
    )
    cost = logger.log_call(
        model_id="claude-haiku-4-5-20251001",
        input_tokens=1_000_000,
        output_tokens=0,
        batch=True,
        enforce_caps=False,
    )
    assert cost == pytest.approx(0.5)  # 1.00 USD/Mtok, halved by the batch tier
    assert logger.run_total_usd == pytest.approx(0.5)
    assert logger.headroom_usd() is not None and logger.headroom_usd() < 0


# ---------------------------------------------------------------------------
# Crash recovery
# ---------------------------------------------------------------------------

def test_submitted_batch_ids_are_persisted_before_polling(
    tmp_path, small_plan, scenarios_by_id, weights
):
    state_path = tmp_path / "batches.jsonl"
    batches = _FakeBatches()
    _, backend = _run_real(
        batches=batches,
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=NegotiationCache(tmp_path / "cache"),
        batch_state_path=state_path,
    )
    entries = [json.loads(l) for l in state_path.read_text().splitlines() if l.strip()]
    submitted = [e for e in entries if e["status"] == "submitted"]
    distributed = [e for e in entries if e["status"] == "distributed"]
    assert len(submitted) == len(batches.creates) == len(distributed)
    assert [e["batch_id"] for e in submitted] == backend.submitted_batch_ids
    assert submitted[0]["n_items"] == len(batches.creates[0])


def test_orphan_batch_from_a_crash_is_cancelled_on_restart(tmp_path):
    """A crash between submit and distribution leaves a batch we can never use.

    Its output is unrecoverable (the restarted cohort's requests are regenerated
    and the real API is not deterministic), so the wave is re-paid once; the
    honest mitigation is to cancel the orphan so Anthropic stops billing work
    whose results will be discarded.
    """
    state_path = tmp_path / "batches.jsonl"
    state_path.write_text(
        json.dumps({"batch_id": "msgbatch_orphan", "status": "submitted"})
        + "\n"
        + json.dumps({"batch_id": "msgbatch_done", "status": "submitted"})
        + "\n"
        + json.dumps({"batch_id": "msgbatch_done", "status": "distributed"})
        + "\n"
    )
    batches = _FakeBatches()
    _real_backend(batches, batch_state_path=state_path)
    assert batches.cancelled == ["msgbatch_orphan"]
    entries = [json.loads(l) for l in state_path.read_text().splitlines() if l.strip()]
    assert entries[-1]["status"] == "orphan_cancelled"
    assert entries[-1]["batch_id"] == "msgbatch_orphan"


def test_orphan_detection_can_be_left_to_the_operator(tmp_path):
    state_path = tmp_path / "batches.jsonl"
    state_path.write_text(
        json.dumps({"batch_id": "msgbatch_orphan", "status": "submitted"}) + "\n"
    )
    batches = _FakeBatches()
    _real_backend(batches, batch_state_path=state_path, cancel_orphans=False)
    assert batches.cancelled == []
    entries = [json.loads(l) for l in state_path.read_text().splitlines() if l.strip()]
    assert entries[-1]["status"] == "orphan_detected"


def test_backend_polls_until_the_batch_has_ended(
    tmp_path, small_plan, scenarios_by_id, weights
):
    batches = _FakeBatches(statuses=["in_progress", "in_progress", "ended"])
    _run_real(
        batches=batches,
        plan=small_plan,
        scenarios_by_id=scenarios_by_id,
        weights=weights,
        cache=NegotiationCache(tmp_path / "cache"),
    )
    assert batches.retrieve_calls >= 3


def test_real_mode_still_requires_a_real_examiner(
    tmp_path, small_plan, scenarios_by_id, weights
):
    """The mock-contamination guard applies to the batched path too."""
    with pytest.raises(ValueError, match="require a real examiner"):
        evaluate_policies_batched(
            thetas=[prior_theta()],
            tier="screen",
            plan=small_plan,
            scenarios_by_id=scenarios_by_id,
            weights=weights,
            cache=NegotiationCache(tmp_path / "cache"),
            orch_config_base=OrchestrationConfig(max_rounds=2),
            backend=_real_backend(_FakeBatches()),
            examiner=None,
        )
