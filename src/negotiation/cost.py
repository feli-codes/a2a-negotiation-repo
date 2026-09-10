"""Per-call cost logging with hard spend caps.

Two caps are enforced before every logged call: a per-run cap (fresh per
CostLogger instance) and the Phase A cap (persisted to disk across runs).
Real prices are populated per model at C6 gate time; the mock model is priced
at zero so the pipeline runs end to end at zero cost.
"""

from __future__ import annotations

import fcntl
import json
import os
import time
from pathlib import Path
from threading import Lock
from typing import Optional


class SpendCapExceeded(RuntimeError):
    pass


# Message Batches API discount: 50 percent of the standard per-token rate on
# every line item (input, output, cache read, cache write), per the Anthropic
# Batches documentation. The price table below carries standard immediate-API
# rates only, so the discount is applied at costing time whenever a call is
# logged with batch=True. The whole tuning loop runs on the Batch API and the
# programme forecast is batch-adjusted, so pricing batch calls at the immediate
# rate would roughly double the recorded spend and trip the caps early.
BATCH_DISCOUNT_FACTOR: float = 0.5


DEFAULT_PRICE_TABLE_USD_PER_MTOK: dict[str, dict[str, float]] = {
    "mock": {"input": 0.0, "output": 0.0, "cache_read": 0.0, "cache_write": 0.0},
    # Claude Haiku 4.5 (immediate Messages API), USD per 1M tokens.
    # Cache-read is a tenth of the input rate; cache-write (ephemeral 5-min)
    # is 1.25x the input rate. Source: Anthropic pricing page.
    "claude-haiku-4-5-20251001": {
        "input": 1.0,
        "output": 5.0,
        "cache_read": 0.10,
        "cache_write": 1.25,
    },
    # Claude Sonnet 4.6, USD per Mtok. The cross-family relationship-damage
    # examiner, and a negotiator candidate in the C6 comparison. Same cache
    # formula as Haiku: read = input/10, write = 1.25x input.
    "claude-sonnet-4-6": {
        "input": 3.0,
        "output": 15.0,
        "cache_read": 0.30,
        "cache_write": 3.75,
    },
    # Gemini 2.5 Flash (Vertex), the examiner-rel-v2 relationship-damage
    # instrument (2026-07-29 DESIGN CHANGE: Google runs the measurement
    # instruments). Indicative pricing at July 2026, matching the entries
    # used by scripts/run_c6_gate.py and scripts/select_examiner_model.py.
    # Billed to the separate Google pool, not the Anthropic ceiling.
    "gemini-2.5-flash": {
        "input": 0.075,
        "output": 0.30,
        "cache_read": 0.019,
        "cache_write": 0.075,
    },
}


class CostLogger:
    def __init__(
        self,
        ledger_path: str | Path,
        totals_path: str | Path,
        run_cap_usd: Optional[float] = None,
        phase_a_cap_usd: Optional[float] = None,
        price_table: Optional[dict[str, dict[str, float]]] = None,
    ):
        self.ledger_path = Path(ledger_path)
        self.totals_path = Path(totals_path)
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        self.totals_path.parent.mkdir(parents=True, exist_ok=True)
        self.run_cap_usd = run_cap_usd
        self.phase_a_cap_usd = phase_a_cap_usd
        self.prices = price_table if price_table is not None else DEFAULT_PRICE_TABLE_USD_PER_MTOK
        self._lock = Lock()
        self._phase_a_total_usd = self._load_phase_a_total()
        self.run_total_usd = 0.0
        # In-memory per-negotiation aggregation (fresh per CostLogger).
        self._per_negotiation: dict[str, dict[str, float]] = {}
        # Totals across all calls this run (for cache-hit rate).
        self._total_input_tokens = 0
        self._total_output_tokens = 0
        self._total_cached_input_tokens = 0

    def _load_phase_a_total(self) -> float:
        if self.totals_path.exists():
            data = json.loads(self.totals_path.read_text())
            return float(data.get("phase_a_total_usd", 0.0))
        return 0.0

    def _append_ledger_entry(
        self,
        *,
        model_id: str,
        input_tokens: int,
        output_tokens: int,
        cached_input_tokens: int,
        cache_write_tokens: int,
        batch: bool,
        cost: float,
        negotiation_id: Optional[str],
        evaluation_id: Optional[str],
        run_id: Optional[str],
    ) -> None:
        entry = {
            "ts": time.time(),
            "model_id": model_id,
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
            "cached_input_tokens": cached_input_tokens,
            "cache_write_tokens": cache_write_tokens,
            "batch": batch,
            "cost_usd": cost,
            "negotiation_id": negotiation_id,
            "evaluation_id": evaluation_id,
            "run_id": run_id,
        }
        with self.ledger_path.open("a") as f:
            f.write(json.dumps(entry) + "\n")

    def _phase_a_add_locked(self, delta: float, *, enforce_cap: bool) -> float:
        """Atomically add `delta` to the on-disk Phase A total.

        Concurrency-safe across processes, which the parallel run chains need:
        an exclusive file lock serialises the read-increment-write and the cap
        is enforced against the fresh on-disk value inside the lock, so two
        concurrent chains cannot jointly overshoot the ceiling. Returns the new
        total.
        """
        lock_path = self.totals_path.with_suffix(self.totals_path.suffix + ".lock")
        with open(lock_path, "w") as lf:
            fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
            try:
                disk_total = self._load_phase_a_total()
                projected = disk_total + delta
                if (
                    enforce_cap
                    and self.phase_a_cap_usd is not None
                    and projected > self.phase_a_cap_usd
                ):
                    raise SpendCapExceeded(
                        f"cost: Phase A cap {self.phase_a_cap_usd:.2f} USD would be "
                        f"exceeded (on-disk total {disk_total:.4f}, +{delta:.4f})"
                    )
                # Process-unique tmp name: a shared tmp path can be renamed away
                # by one writer while another sits between write and replace.
                tmp = self.totals_path.with_suffix(
                    self.totals_path.suffix + f".tmp.{os.getpid()}"
                )
                tmp.write_text(
                    json.dumps(
                        {"phase_a_total_usd": projected}, indent=2, sort_keys=True
                    )
                )
                tmp.replace(self.totals_path)
                return projected
            finally:
                fcntl.flock(lf.fileno(), fcntl.LOCK_UN)

    @property
    def phase_a_total_usd(self) -> float:
        """The global Phase A total, re-read from disk so it includes any
        concurrent chain's spend. It fails closed: an unreadable totals file
        raises rather than reporting a stale, lower figure that would grant
        headroom exactly when the accounting is broken."""
        return self._load_phase_a_total()

    def compute_cost_usd(
        self,
        model_id: str,
        input_tokens: int,
        output_tokens: int,
        cached_input_tokens: int,
        cache_write_tokens: int = 0,
        batch: bool = False,
    ) -> float:
        """Anthropic-style semantics.

        input_tokens is the fresh input count (already excludes cache reads
        and cache writes). cached_input_tokens is the cache-read count
        (Anthropic's `cache_read_input_tokens`). cache_write_tokens is the
        cache-creation count (Anthropic's `cache_creation_input_tokens`).

        batch: when True the whole line is multiplied by BATCH_DISCOUNT_FACTOR.
        The price table holds standard immediate-API rates, so this is the only
        place the batch tier is priced.
        """
        price = self.prices.get(model_id)
        if price is None:
            raise KeyError(f"cost: no price table entry for model {model_id!r}")
        gross = (
            input_tokens * price["input"]
            + output_tokens * price["output"]
            + cached_input_tokens * price["cache_read"]
            + cache_write_tokens * price.get("cache_write", price["input"])
        ) / 1_000_000.0
        return gross * BATCH_DISCOUNT_FACTOR if batch else gross

    def log_call(
        self,
        *,
        model_id: str,
        input_tokens: int,
        output_tokens: int,
        cached_input_tokens: int = 0,
        cache_write_tokens: int = 0,
        batch: bool = False,
        negotiation_id: Optional[str] = None,
        evaluation_id: Optional[str] = None,
        run_id: Optional[str] = None,
        enforce_caps: bool = True,
    ) -> float:
        """Price one call, enforce the caps, and append it to the ledger.

        enforce_caps=False records the call without raising SpendCapExceeded.
        It exists for one situation: the Batch API bills a whole wave in one
        shot, so by the time the results are read the tokens are already spent
        and refusing to record them would corrupt the ledger. The gate on new
        paid work in that path is `headroom_usd()`, checked before every
        submission by batch_exec.AnthropicWaveBackend._precheck_spend.
        Everything on the immediate path leaves this True.
        """
        cost = self.compute_cost_usd(
            model_id,
            input_tokens,
            output_tokens,
            cached_input_tokens,
            cache_write_tokens,
            batch=batch,
        )
        with self._lock:
            projected_run = self.run_total_usd + cost
            if enforce_caps:
                if self.run_cap_usd is not None and projected_run > self.run_cap_usd:
                    raise SpendCapExceeded(
                        f"cost: run cap {self.run_cap_usd:.2f} USD would be exceeded "
                        f"(current {self.run_total_usd:.4f}, +{cost:.4f})"
                    )
            # Phase A total: an atomic on-disk increment with the cap enforced
            # against the fresh value, so concurrent chains cannot jointly
            # overshoot. A cap refusal writes nothing. Any other accounting
            # failure, such as a corrupt or unwritable totals file, must not
            # lose the audit record of tokens already spent by the time log_call
            # runs, so the ledger entry is appended before failing closed.
            try:
                self._phase_a_total_usd = self._phase_a_add_locked(
                    cost, enforce_cap=enforce_caps
                )
            except SpendCapExceeded:
                raise
            except Exception as exc:
                self._append_ledger_entry(
                    model_id=model_id,
                    input_tokens=input_tokens,
                    output_tokens=output_tokens,
                    cached_input_tokens=cached_input_tokens,
                    cache_write_tokens=cache_write_tokens,
                    batch=batch,
                    cost=cost,
                    negotiation_id=negotiation_id,
                    evaluation_id=evaluation_id,
                    run_id=run_id,
                )
                raise RuntimeError(
                    "cost: Phase A totals are unavailable "
                    f"({type(exc).__name__}: {exc}); the ledger entry was "
                    "written, refusing further paid work"
                ) from exc
            self._append_ledger_entry(
                model_id=model_id,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cached_input_tokens=cached_input_tokens,
                cache_write_tokens=cache_write_tokens,
                batch=batch,
                cost=cost,
                negotiation_id=negotiation_id,
                evaluation_id=evaluation_id,
                run_id=run_id,
            )
            self.run_total_usd += cost
            self._total_input_tokens += input_tokens
            self._total_output_tokens += output_tokens
            self._total_cached_input_tokens += cached_input_tokens
            if negotiation_id is not None:
                agg = self._per_negotiation.setdefault(
                    negotiation_id,
                    {
                        "cost_usd": 0.0,
                        "input_tokens": 0,
                        "output_tokens": 0,
                        "cached_input_tokens": 0,
                        "calls": 0,
                    },
                )
                agg["cost_usd"] += cost
                agg["input_tokens"] += input_tokens
                agg["output_tokens"] += output_tokens
                agg["cached_input_tokens"] += cached_input_tokens
                agg["calls"] += 1
        return cost

    def headroom_usd(self) -> Optional[float]:
        """Remaining spend before the tighter of the two caps bites.

        None when neither cap is set. Used by the batch executor to refuse a
        whole batch before submitting it: log_call's caps only fire once the
        tokens have been spent, too late for an endpoint that bills a hundred
        requests in one shot.
        """
        with self._lock:
            headrooms = []
            if self.run_cap_usd is not None:
                headrooms.append(self.run_cap_usd - self.run_total_usd)
            if self.phase_a_cap_usd is not None:
                # Fresh from disk so a concurrent chain's spend counts.
                headrooms.append(self.phase_a_cap_usd - self.phase_a_total_usd)
        if not headrooms:
            return None
        return min(headrooms)

    def per_negotiation(self, negotiation_id: str) -> dict[str, float]:
        """Read the running aggregate for one negotiation (fresh per logger)."""
        return dict(
            self._per_negotiation.get(
                negotiation_id,
                {
                    "cost_usd": 0.0,
                    "input_tokens": 0,
                    "output_tokens": 0,
                    "cached_input_tokens": 0,
                    "calls": 0,
                },
            )
        )

    @property
    def total_input_tokens(self) -> int:
        return self._total_input_tokens

    @property
    def total_output_tokens(self) -> int:
        return self._total_output_tokens

    @property
    def total_cached_input_tokens(self) -> int:
        return self._total_cached_input_tokens

    @property
    def cache_hit_rate(self) -> float:
        """Fraction of input tokens served from cache. Zero if no calls yet."""
        if self._total_input_tokens == 0:
            return 0.0
        return self._total_cached_input_tokens / self._total_input_tokens
