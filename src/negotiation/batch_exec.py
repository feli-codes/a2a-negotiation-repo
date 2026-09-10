"""Wave-wise Batch API execution for the tuning loop.

Phase9 Section 3 mandates the Message Batches API for every tuning-loop call:
the per-negotiation programme forecast is batch-adjusted, and running the
tuning loop through the immediate endpoint would roughly double it and breach
the 1,000 USD Phase A ceiling.

The difficulty is that a negotiation is sequential, each turn conditioned on
the previous one, so a single negotiation cannot be batched. What can be
batched is the cross-section: at any instant many concurrent negotiations each
have exactly one pending LLM call, and those calls do not depend on each other.

The executor therefore runs negotiations concurrently and batches across them,
in waves:

    1. Every live negotiation runs in its own worker thread, driving the
       ordinary `orchestrator.run_negotiation` against a client whose
       `generate_turn` enqueues a request and blocks.
    2. When every live negotiation is blocked on a request, the coordinator
       takes the whole queue as one wave, resolves it (one Message Batch in
       real mode, a synchronous loop over the deterministic mock in mock mode),
       distributes the results, and each negotiation advances one turn.
    3. A negotiation that terminates leaves the pool, so waves narrow as the
       cohort finishes. A guard-retry re-prompt is another request and lands in
       the next wave.

The orchestrator, the prompts, the guards and the record packing are untouched;
only the source of one turn's bytes changes. That is what makes the correctness
property tractable: in mock mode a batched evaluation produces records
byte-identical to the sequential path, because the same `generate_turn` is
called with the same arguments in the same per-turn order, merely interleaved
differently across independent negotiations.

Failure modes and their handling:

- Malformed batch output: `AnthropicClient.parse_response` raises GuardViolation
  as on the immediate path, the exception is handed to the blocked worker, and
  the orchestrator's retry-with-corrective-note logic classifies it identically,
  including the protocol_violation abort on exhaustion.
- A hard-errored or expired batch item: resubmitted a bounded number of times
  (`max_item_retries`); on exhaustion the cell fails loudly and the evaluator
  refuses to score a tier with a missing cell rather than averaging over fewer
  negotiations.
- Spend cap: checked before every submission against an estimated wave cost, so
  a cap is never discovered after the money is spent. Realised per-call costs
  are always written to the ledger, since the money is already gone, and the
  next wave's pre-check then refuses. A refusal leaves every completed
  negotiation cached and the optimiser checkpoint intact, so the run resumes
  after a cap raise.
- Crash between submission and distribution: the submitted batch id is
  persisted before polling starts, so an orphan can be found and cancelled on
  restart. The in-flight wave's output is lost and re-paid once, at most one
  wave: the batch cannot usefully be re-attached, because the real API is not
  deterministic and the restarted cohort diverges from the requests in that
  batch. Cached records are the source of truth on restart, so everything
  completed before the crash is free.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Optional, Protocol, Sequence

from .cost import SpendCapExceeded
from .errors import GuardViolation
from .orchestrator import OrchestrationConfig, run_negotiation
from .schemas import CachedRecord, Turn


# Conservative default estimate of one negotiator call's batch-tier cost, used
# only for the pre-submission spend-cap check; realised cost is logged from the
# response usage. Derived from the Step A measurement of 0.0264 USD per
# negotiation batch-adjusted over roughly 11.6 calls, about 0.0023 USD per call,
# rounded up for headroom.
DEFAULT_COST_PER_CALL_ESTIMATE_USD: float = 0.003

# Safety multiple applied to the estimate before a wave is submitted. A wave is
# refused unless the remaining headroom covers this many times its estimated
# cost, so an under-estimate cannot walk the ledger past a cap.
SPEND_PRECHECK_SAFETY_FACTOR: float = 2.0


class BatchItemFailed(RuntimeError):
    """A batch item never produced a usable response within its retry budget."""


# ---------------------------------------------------------------------------
# Units of work
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class NegotiationCell:
    """One (scenario, seed) negotiation to be generated under one policy.

    `key` is the executor-internal identity of the cell and must be unique
    within a run; the evaluator makes it unique across candidate policies too.
    `negotiation_id` is the human-facing id used for cost attribution and is
    the same string the sequential path uses, so per-negotiation cost
    aggregation is comparable across the two paths.
    """

    key: str
    scenario: dict
    seed: int
    creditor_logits: list[list[float]]
    debtor_logits: list[list[float]]
    config: OrchestrationConfig
    negotiation_id: str


@dataclass
class BatchCall:
    """One pending LLM call: a single turn of a single negotiation."""

    custom_id: str
    cell_key: str
    negotiation_id: str
    role: str
    state: str
    turn_index: int
    kwargs: dict[str, Any]
    # Resolution, filled in by the coordinator.
    done: bool = False
    value: Optional[tuple[Turn, dict[str, int]]] = None
    error: Optional[BaseException] = None


@dataclass
class Resolution:
    """A resolved call: either a (turn, token_counts) pair or an exception."""

    value: Optional[tuple[Turn, dict[str, int]]] = None
    error: Optional[BaseException] = None


class WaveBackend(Protocol):
    """Resolves a whole wave of pending calls."""

    is_mock: bool
    model_id: str

    def resolve_wave(self, calls: Sequence[BatchCall]) -> dict[str, Resolution]:
        """Return a Resolution per `call.custom_id`. Must cover every call."""
        ...


# ---------------------------------------------------------------------------
# Mock backend: zero cost, deterministic, synchronous
# ---------------------------------------------------------------------------

class MockWaveBackend:
    """Resolves waves by calling the deterministic mock client in-process.

    Zero tokens, zero cost, no network. Each call is dispatched to the mock for
    its role with exactly the kwargs the orchestrator passed, which is what
    makes the batched mock path produce records byte-identical to the sequential
    one. The mock is a pure function of those kwargs, so the order in which a
    wave's calls resolve cannot matter.
    """

    is_mock = True

    def __init__(
        self,
        *,
        creditor_client: Any,
        debtor_client: Any,
        cost_logger: Optional[Any] = None,
        run_id: Optional[str] = None,
    ):
        if not getattr(creditor_client, "is_mock", False) or not getattr(
            debtor_client, "is_mock", False
        ):
            raise ValueError(
                "MockWaveBackend: both clients must report is_mock=True; pass "
                "AnthropicWaveBackend for real clients"
            )
        self._creditor = creditor_client
        self._debtor = debtor_client
        self.model_id = getattr(creditor_client, "model_id", "mock")
        self._cost_logger = cost_logger
        self._run_id = run_id
        self.waves_resolved = 0
        self.wave_sizes: list[int] = []

    def _client_for(self, role: str) -> Any:
        if role == "creditor":
            return self._creditor
        if role == "debtor":
            return self._debtor
        raise ValueError(f"MockWaveBackend: unknown role {role!r}")

    def resolve_wave(self, calls: Sequence[BatchCall]) -> dict[str, Resolution]:
        self.waves_resolved += 1
        self.wave_sizes.append(len(calls))
        out: dict[str, Resolution] = {}
        for call in calls:
            client = self._client_for(call.role)
            try:
                turn, counts = client.generate_turn(**call.kwargs)
            except GuardViolation as gv:
                out[call.custom_id] = Resolution(error=gv)
                continue
            if self._cost_logger is not None:
                # Zero-priced, but logged so the mock run exercises the same
                # accounting path the real run uses.
                self._cost_logger.log_call(
                    model_id=self.model_id,
                    input_tokens=int(counts.get("input_tokens", 0)),
                    output_tokens=int(counts.get("output_tokens", 0)),
                    cached_input_tokens=int(counts.get("cached_input_tokens", 0)),
                    cache_write_tokens=int(counts.get("cache_write_tokens", 0)),
                    batch=True,
                    negotiation_id=call.negotiation_id,
                    run_id=self._run_id,
                )
            out[call.custom_id] = Resolution(value=(turn, counts))
        return out


# ---------------------------------------------------------------------------
# Real backend: Anthropic Message Batches API
# ---------------------------------------------------------------------------

@dataclass
class _ItemOutcome:
    message: Optional[Any] = None
    failure: Optional[str] = None
    retryable: bool = False


class AnthropicWaveBackend:
    """Resolves waves through the Anthropic Message Batches API.

    Request construction and response parsing are delegated to the same
    `AnthropicClient` the immediate path uses (`build_request_params` and
    `parse_response`), so the R1 accumulating-prefix `cache_control` breakpoint,
    the tool schema, the forced tool choice, the model id and the max_tokens cap
    are identical by construction rather than by inspection.
    """

    is_mock = False

    def __init__(
        self,
        *,
        client: Any,
        batches: Optional[Any] = None,
        cost_logger: Optional[Any] = None,
        poll_interval_s: float = 30.0,
        max_wait_s: float = 24 * 3600.0,
        max_item_retries: int = 2,
        batch_state_path: Optional[str | Path] = None,
        run_id: Optional[str] = None,
        cost_per_call_estimate_usd: float = DEFAULT_COST_PER_CALL_ESTIMATE_USD,
        sleep: Callable[[float], None] = time.sleep,
        cancel_orphans: bool = True,
    ):
        """
        client: an `AnthropicClient`, used for request building and parsing.
        batches: the SDK batches resource, defaulting to
                 `client.sdk.messages.batches`. Tests inject a fake
                 create/retrieve/results stub.
        batch_state_path: JSONL file recording every submitted batch id before
                 polling begins, so a crash leaves an auditable orphan.
        """
        self._client = client
        self.model_id = getattr(client, "model_id", "unknown")
        if batches is not None:
            self._batches = batches
        else:
            self._batches = client.sdk.messages.batches
        self._cost_logger = cost_logger
        self._poll_interval_s = poll_interval_s
        self._max_wait_s = max_wait_s
        self._max_item_retries = max_item_retries
        self._state_path = Path(batch_state_path) if batch_state_path else None
        self._run_id = run_id
        self._cost_per_call = cost_per_call_estimate_usd
        self._sleep = sleep
        self._cancel_orphans = cancel_orphans
        self.waves_resolved = 0
        self.wave_sizes: list[int] = []
        self.submitted_batch_ids: list[str] = []
        if self._state_path is not None:
            self.recover_orphans()

    # -- crash recovery ---------------------------------------------------

    def recover_orphans(self) -> list[str]:
        """Find batches submitted but never distributed, and cancel them.

        A crash between `create` and result distribution leaves a batch running
        whose output is unusable: the restarted cohort regenerates its requests
        and, the real API not being deterministic, they do not correspond to the
        in-flight ones. Cancelling stops the provider billing for that work. The
        wave is re-paid once on resume; everything already cached is free.
        """
        if self._state_path is None or not self._state_path.exists():
            return []
        submitted: dict[str, dict] = {}
        for line in self._state_path.read_text().splitlines():
            if not line.strip():
                continue
            entry = json.loads(line)
            bid = entry.get("batch_id")
            if bid is None:
                continue
            if entry.get("status") == "submitted":
                submitted[bid] = entry
            else:
                submitted.pop(bid, None)
        orphans = sorted(submitted)
        for bid in orphans:
            if self._cancel_orphans:
                try:
                    self._batches.cancel(bid)
                    self._record_state(batch_id=bid, status="orphan_cancelled")
                except Exception as exc:  # pragma: no cover - network shapes vary
                    self._record_state(
                        batch_id=bid,
                        status="orphan_cancel_failed",
                        detail=repr(exc),
                    )
            else:
                self._record_state(batch_id=bid, status="orphan_detected")
        return orphans

    def _record_state(self, **entry: Any) -> None:
        if self._state_path is None:
            return
        self._state_path.parent.mkdir(parents=True, exist_ok=True)
        entry.setdefault("ts", time.time())
        entry.setdefault("run_id", self._run_id)
        with self._state_path.open("a") as f:
            f.write(json.dumps(entry, sort_keys=True) + "\n")

    # -- spend caps -------------------------------------------------------

    def _precheck_spend(self, n_calls: int) -> None:
        """Refuse a wave before submitting it if the caps cannot cover it.

        log_call's own caps fire only once tokens have been spent, too late for
        an endpoint that bills a whole wave in one shot. Raising here leaves
        nothing submitted, so the cache and the optimiser checkpoint are
        untouched and the run resumes after a cap raise.
        """
        if self._cost_logger is None:
            return
        headroom = self._cost_logger.headroom_usd()
        if headroom is None:
            return
        needed = n_calls * self._cost_per_call * SPEND_PRECHECK_SAFETY_FACTOR
        if headroom < needed:
            raise SpendCapExceeded(
                f"batch_exec: refusing to submit a wave of {n_calls} calls. "
                f"Estimated need {needed:.4f} USD (at {self._cost_per_call:.4f} "
                f"USD/call x {SPEND_PRECHECK_SAFETY_FACTOR:g} safety) exceeds the "
                f"remaining cap headroom of {headroom:.4f} USD. Nothing was "
                "submitted; completed negotiations are cached and the run "
                "resumes once a cap is raised."
            )

    # -- one wave ---------------------------------------------------------

    def resolve_wave(self, calls: Sequence[BatchCall]) -> dict[str, Resolution]:
        self.waves_resolved += 1
        self.wave_sizes.append(len(calls))
        by_id = {c.custom_id: c for c in calls}
        params_by_id = {
            c.custom_id: self._client.build_request_params(
                role=c.kwargs["role"],
                state=c.kwargs["state"],
                scenario=c.kwargs["scenario"],
                corrective_note=c.kwargs.get("corrective_note"),
                standing_offer=c.kwargs.get("standing_offer"),
                dialogue_so_far=c.kwargs.get("dialogue_so_far"),
            )
            for c in calls
        }

        outcomes = self._resolve_with_retries(params_by_id, by_id)

        out: dict[str, Resolution] = {}
        for custom_id, call in by_id.items():
            outcome = outcomes.get(custom_id)
            if outcome is None or outcome.message is None:
                reason = (
                    outcome.failure
                    if outcome is not None and outcome.failure
                    else "no result returned for this item"
                )
                out[custom_id] = Resolution(
                    error=BatchItemFailed(
                        f"batch item {custom_id} ({call.negotiation_id}, "
                        f"{call.role} turn {call.turn_index}) failed after "
                        f"{self._max_item_retries} retries: {reason}"
                    )
                )
                continue
            # Cost is logged for every returned item, malformed content
            # included: the call was billed either way, and per-call logging on
            # every real call is an invariant.
            self._log_item(call, outcome.message)
            try:
                turn, counts = self._client.parse_response(
                    outcome.message,
                    role=call.role,
                    state=call.state,
                    turn_index=call.turn_index,
                )
            except GuardViolation as gv:
                out[custom_id] = Resolution(error=gv)
                continue
            out[custom_id] = Resolution(value=(turn, counts))
        return out

    def _resolve_with_retries(
        self, params_by_id: dict[str, dict], by_id: dict[str, BatchCall]
    ) -> dict[str, _ItemOutcome]:
        """Submit, poll and fetch; resubmit retryable failures, bounded."""
        results: dict[str, _ItemOutcome] = {}
        outstanding = dict(params_by_id)
        attempt = 0
        while outstanding:
            round_outcomes = self._run_batch_round(outstanding)
            retry: dict[str, dict] = {}
            for custom_id, outcome in round_outcomes.items():
                if outcome.message is not None:
                    results[custom_id] = outcome
                elif outcome.retryable and attempt < self._max_item_retries:
                    retry[custom_id] = outstanding[custom_id]
                else:
                    results[custom_id] = outcome
            outstanding = retry
            attempt += 1
        return results

    def _run_batch_round(
        self, params_by_id: dict[str, dict]
    ) -> dict[str, _ItemOutcome]:
        self._precheck_spend(len(params_by_id))
        requests = [
            {"custom_id": custom_id, "params": params}
            for custom_id, params in params_by_id.items()
        ]
        batch = self._batches.create(requests=requests)
        batch_id = getattr(batch, "id", None) or batch["id"]
        self.submitted_batch_ids.append(batch_id)
        self._record_state(
            batch_id=batch_id,
            status="submitted",
            n_items=len(requests),
            custom_ids=sorted(params_by_id),
        )
        try:
            self._poll_until_ended(batch_id)
            outcomes = self._fetch_results(batch_id, set(params_by_id))
        finally:
            # Written even on failure: the batch is no longer in flight from
            # this process's point of view, so it must not be treated as an
            # orphan to cancel on the next start.
            self._record_state(batch_id=batch_id, status="distributed")
        return outcomes

    def _poll_until_ended(self, batch_id: str) -> None:
        waited = 0.0
        while True:
            batch = self._batches.retrieve(batch_id)
            status = getattr(batch, "processing_status", None)
            if status is None and isinstance(batch, dict):
                status = batch.get("processing_status")
            if status == "ended":
                return
            if waited >= self._max_wait_s:
                raise TimeoutError(
                    f"batch_exec: batch {batch_id} still {status!r} after "
                    f"{waited:.0f}s (max_wait_s={self._max_wait_s:.0f})"
                )
            self._sleep(self._poll_interval_s)
            waited += self._poll_interval_s

    def _fetch_results(
        self, batch_id: str, expected: set[str]
    ) -> dict[str, _ItemOutcome]:
        outcomes: dict[str, _ItemOutcome] = {}
        for item in self._batches.results(batch_id):
            custom_id = getattr(item, "custom_id", None)
            if custom_id is None and isinstance(item, dict):
                custom_id = item.get("custom_id")
            result = getattr(item, "result", None)
            if result is None and isinstance(item, dict):
                result = item.get("result")
            outcomes[custom_id] = self._classify(result)
        for custom_id in expected - set(outcomes):
            # An item the API never reported on. Treat as retryable: a lost
            # item is far more likely transient than a permanently bad request.
            outcomes[custom_id] = _ItemOutcome(
                failure="item missing from batch results", retryable=True
            )
        return outcomes

    @staticmethod
    def _classify(result: Any) -> _ItemOutcome:
        rtype = getattr(result, "type", None)
        if rtype is None and isinstance(result, dict):
            rtype = result.get("type")
        if rtype == "succeeded":
            message = getattr(result, "message", None)
            if message is None and isinstance(result, dict):
                message = result.get("message")
            if message is None:
                return _ItemOutcome(
                    failure="succeeded result carried no message", retryable=True
                )
            return _ItemOutcome(message=message)
        if rtype == "errored":
            error = getattr(result, "error", None)
            if error is None and isinstance(result, dict):
                error = result.get("error")
            etype = getattr(error, "type", None)
            if etype is None and isinstance(error, dict):
                etype = error.get("type")
            # invalid_request is a permanent defect in the request as built, so
            # resubmitting it unchanged would fail identically and burn budget.
            retryable = etype != "invalid_request"
            return _ItemOutcome(failure=f"errored ({etype})", retryable=retryable)
        if rtype in {"expired", "canceled"}:
            return _ItemOutcome(failure=str(rtype), retryable=True)
        return _ItemOutcome(failure=f"unknown result type {rtype!r}", retryable=False)

    def _log_item(self, call: BatchCall, message: Any) -> None:
        if self._cost_logger is None:
            return
        counts = self._client.token_counts(message)
        # enforce_caps=False: these tokens are already spent, so the ledger must
        # record them. The gate on new work is `_precheck_spend`, which runs
        # before the next submission and refuses once headroom is gone.
        self._cost_logger.log_call(
            model_id=self.model_id,
            input_tokens=counts["input_tokens"],
            output_tokens=counts["output_tokens"],
            cached_input_tokens=counts["cached_input_tokens"],
            cache_write_tokens=counts["cache_write_tokens"],
            batch=True,
            negotiation_id=call.negotiation_id,
            run_id=self._run_id,
            enforce_caps=False,
        )


# ---------------------------------------------------------------------------
# The blocking client handed to the orchestrator
# ---------------------------------------------------------------------------

class _BatchingClient:
    """LLMClient whose generate_turn enqueues a request and blocks on it.

    One instance per negotiation, used as both the creditor and the debtor
    client, dispatching on the `role` kwarg the orchestrator passes as the
    backends do. `is_mock` mirrors the backend so cache namespacing and the
    creditor/debtor kind check in `run_negotiation` behave as on the sequential
    path.
    """

    def __init__(self, executor: "BatchExecutor", cell: NegotiationCell):
        self._executor = executor
        self._cell = cell
        self.is_mock = executor.is_mock
        self.model_id = executor.model_id
        self._calls = 0

    def generate_turn(
        self,
        *,
        role: str,
        state: str,
        scenario: dict[str, Any],
        turn_index: int,
        seed: int,
        corrective_note: Optional[str] = None,
        standing_offer: Optional[dict[str, Any]] = None,
        dialogue_so_far: Optional[list[dict[str, Any]]] = None,
    ) -> tuple[Turn, dict[str, int]]:
        self._calls += 1
        kwargs = {
            "role": role,
            "state": state,
            "scenario": scenario,
            "turn_index": turn_index,
            "seed": seed,
            "corrective_note": corrective_note,
            "standing_offer": standing_offer,
            "dialogue_so_far": dialogue_so_far,
        }
        call = BatchCall(
            custom_id="",  # assigned by the coordinator, per wave
            cell_key=self._cell.key,
            negotiation_id=self._cell.negotiation_id,
            role=role,
            state=state,
            turn_index=turn_index,
            kwargs=kwargs,
        )
        return self._executor._submit_and_wait(call)


# ---------------------------------------------------------------------------
# Coordinator
# ---------------------------------------------------------------------------

@dataclass
class BatchRunResult:
    """Outcome of driving a set of cells through the executor."""

    records: dict[str, CachedRecord] = field(default_factory=dict)
    failures: dict[str, BaseException] = field(default_factory=dict)
    n_waves: int = 0
    wave_sizes: list[int] = field(default_factory=list)
    n_calls: int = 0

    @property
    def ok(self) -> bool:
        return not self.failures


class BatchExecutor:
    """Drives a set of negotiation cells concurrently through wave-wise batches.

    `on_complete(cell_key, record)` is called from the coordinator thread at
    wave boundaries for each negotiation that has just finished, so callers can
    score the examiner and write the cache incrementally and sequentially; the
    examiner is a separate provider and stays outside the Anthropic batch.
    Doing it at wave boundaries bounds crash exposure to one wave rather than
    the whole cohort and keeps every examiner call on a single thread.
    """

    def __init__(
        self,
        *,
        backend: WaveBackend,
        max_concurrent: Optional[int] = None,
        on_complete: Optional[Callable[[str, CachedRecord], None]] = None,
    ):
        if max_concurrent is not None and max_concurrent < 1:
            raise ValueError("BatchExecutor: max_concurrent must be >= 1 or None")
        self._backend = backend
        self._max_concurrent = max_concurrent
        self._on_complete = on_complete
        self.is_mock = bool(getattr(backend, "is_mock", False))
        self.model_id = getattr(backend, "model_id", "unknown")

        self._cv = threading.Condition()
        self._queue: list[BatchCall] = []
        self._n_live = 0
        self._n_waiting = 0
        self._records: dict[str, CachedRecord] = {}
        self._failures: dict[str, BaseException] = {}
        self._completed: list[str] = []
        self._threads: list[threading.Thread] = []
        self._aborted: Optional[BaseException] = None
        self._n_calls = 0
        self._wave_sizes: list[int] = []

    # -- worker-facing API ------------------------------------------------

    def _submit_and_wait(self, call: BatchCall) -> tuple[Turn, dict[str, int]]:
        with self._cv:
            if self._aborted is not None:
                raise RuntimeError(
                    "batch_exec: run aborted before this call could be submitted"
                ) from self._aborted
            self._queue.append(call)
            self._n_waiting += 1
            self._n_calls += 1
            self._cv.notify_all()
            while not call.done:
                self._cv.wait()
        if call.error is not None:
            raise call.error
        assert call.value is not None
        return call.value

    def _worker(self, cell: NegotiationCell) -> None:
        record: Optional[CachedRecord] = None
        error: Optional[BaseException] = None
        try:
            client = _BatchingClient(self, cell)
            record = run_negotiation(
                scenario=cell.scenario,
                seed=cell.seed,
                creditor_client=client,
                debtor_client=client,
                creditor_logits=cell.creditor_logits,
                debtor_logits=cell.debtor_logits,
                config=cell.config,
                # Cost is logged by the backend, with the batch flag and the
                # batch-tier price, rather than per turn by the orchestrator, so
                # the ledger carries batch pricing and is not double-counted.
                cost_logger=None,
                negotiation_id=cell.negotiation_id,
            )
        except BaseException as exc:  # noqa: BLE001 - recorded per cell
            error = exc
        with self._cv:
            if error is None:
                assert record is not None
                self._records[cell.key] = record
                self._completed.append(cell.key)
            else:
                self._failures[cell.key] = error
            self._n_live -= 1
            self._cv.notify_all()

    # -- coordinator ------------------------------------------------------

    def run(self, cells: Sequence[NegotiationCell]) -> BatchRunResult:
        """Drive every cell to completion, batching across them in waves."""
        self._reset()
        pending = list(cells)
        if not pending:
            return BatchRunResult()

        wave_no = 0
        try:
            while True:
                self._flush_completed()
                pending = self._admit(pending)
                wave = self._await_wave()
                if wave is None:
                    if pending:
                        continue
                    break
                wave_no += 1
                for i, call in enumerate(wave):
                    # Unique within the batch, which is all the API requires,
                    # and free of the charset and length risk in the cell keys.
                    call.custom_id = f"w{wave_no}i{i}"
                self._wave_sizes.append(len(wave))
                try:
                    resolutions = self._backend.resolve_wave(wave)
                except BaseException as exc:  # noqa: BLE001 - re-raised below
                    # The wave's calls were already popped off the queue, so
                    # _abort cannot reach them; fail them here or the workers
                    # blocked on call.done would never wake and _join would
                    # stall for its full per-thread timeout on every one.
                    with self._cv:
                        for call in wave:
                            call.error = RuntimeError(
                                "batch_exec: wave submission failed"
                            )
                            call.error.__cause__ = exc
                            call.done = True
                        self._n_waiting = 0
                        self._cv.notify_all()
                    raise
                self._distribute(wave, resolutions)
            self._flush_completed()
        except BaseException as exc:  # noqa: BLE001 - re-raised after unwind
            self._abort(exc)
            self._join()
            self._flush_completed(swallow=True)
            raise
        self._join()
        return BatchRunResult(
            records=dict(self._records),
            failures=dict(self._failures),
            n_waves=len(self._wave_sizes),
            wave_sizes=list(self._wave_sizes),
            n_calls=self._n_calls,
        )

    def _reset(self) -> None:
        with self._cv:
            self._queue.clear()
            self._n_live = 0
            self._n_waiting = 0
            self._records.clear()
            self._failures.clear()
            self._completed.clear()
            self._threads = []
            self._aborted = None
            self._n_calls = 0
            self._wave_sizes = []

    def _admit(self, pending: list[NegotiationCell]) -> list[NegotiationCell]:
        """Start workers for as many pending cells as the concurrency cap allows.

        n_live is incremented in this thread before the worker starts, so a
        just-admitted negotiation that has not yet enqueued its first call keeps
        the wave condition false and cannot be left out of the wave.
        """
        while pending:
            with self._cv:
                if (
                    self._max_concurrent is not None
                    and self._n_live >= self._max_concurrent
                ):
                    break
                cell = pending.pop(0)
                self._n_live += 1
            thread = threading.Thread(
                target=self._worker, args=(cell,), name=f"neg-{cell.key}", daemon=True
            )
            self._threads.append(thread)
            thread.start()
        return pending

    def _await_wave(self) -> Optional[list[BatchCall]]:
        """Block until every live negotiation is waiting, then take the queue.

        Returns None when there is nothing left to resolve (all workers done),
        which either ends the run or sends the coordinator back to admit more.
        """
        with self._cv:
            while True:
                if self._n_live == 0 and not self._queue:
                    return None
                if self._queue and self._n_waiting == self._n_live:
                    wave = list(self._queue)
                    self._queue.clear()
                    return wave
                self._cv.wait()

    def _distribute(
        self, wave: Sequence[BatchCall], resolutions: dict[str, Resolution]
    ) -> None:
        with self._cv:
            for call in wave:
                res = resolutions.get(call.custom_id)
                if res is None:
                    call.error = BatchItemFailed(
                        f"backend returned no resolution for {call.custom_id}"
                    )
                else:
                    call.value = res.value
                    call.error = res.error
                call.done = True
            # Every waiting worker has been resolved, so the wait count resets
            # to zero; the next wave can only form once they have all advanced.
            self._n_waiting = 0
            self._cv.notify_all()

    def _flush_completed(self, *, swallow: bool = False) -> None:
        """Hand freshly finished negotiations to on_complete, sequentially."""
        while True:
            with self._cv:
                if not self._completed:
                    return
                key = self._completed.pop(0)
                record = self._records[key]
            if self._on_complete is None:
                continue
            try:
                self._on_complete(key, record)
            except BaseException:
                if swallow:
                    continue
                raise

    def _abort(self, exc: BaseException) -> None:
        """Fail every blocked and future call so the workers unwind promptly."""
        with self._cv:
            self._aborted = exc
            for call in self._queue:
                call.error = RuntimeError("batch_exec: run aborted")
                call.done = True
            self._queue.clear()
            self._n_waiting = 0
            self._cv.notify_all()

    def _join(self) -> None:
        for thread in self._threads:
            thread.join(timeout=60.0)


__all__ = [
    "AnthropicWaveBackend",
    "BatchCall",
    "BatchExecutor",
    "BatchItemFailed",
    "BatchRunResult",
    "MockWaveBackend",
    "NegotiationCell",
    "Resolution",
    "WaveBackend",
]
