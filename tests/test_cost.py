import json

import pytest

from negotiation.cost import CostLogger, SpendCapExceeded


PRICES = {
    "mock": {"input": 0.0, "output": 0.0, "cache_read": 0.0, "cache_write": 0.0},
    "test-model": {
        "input": 3.0,
        "output": 15.0,
        "cache_read": 0.30,
        "cache_write": 3.75,
    },  # USD per Mtok
}


def _logger(tmp_path, run_cap=None, phase_cap=None):
    return CostLogger(
        ledger_path=tmp_path / "cost_log.jsonl",
        totals_path=tmp_path / "spend_totals.json",
        run_cap_usd=run_cap,
        phase_a_cap_usd=phase_cap,
        price_table=PRICES,
    )


def test_mock_calls_are_free(tmp_path):
    logger = _logger(tmp_path)
    cost = logger.log_call(model_id="mock", input_tokens=1000, output_tokens=500)
    assert cost == 0.0
    assert logger.run_total_usd == 0.0
    assert logger.phase_a_total_usd == 0.0


def test_cost_computation_uses_anthropic_semantics(tmp_path):
    """Anthropic: input_tokens is fresh (already excludes cache reads and
    writes); cache_read and cache_write are separate line items.
    """
    logger = _logger(tmp_path)
    cost = logger.log_call(
        model_id="test-model",
        input_tokens=800_000,        # fresh input at 3/Mtok    = 2.40
        output_tokens=1_000_000,     # output at 15/Mtok        = 15.00
        cached_input_tokens=200_000, # cache reads at 0.30/Mtok = 0.06
        cache_write_tokens=100_000,  # cache writes at 3.75/Mtok = 0.375
    )
    assert cost == pytest.approx(17.835, abs=1e-9)


def test_cache_hit_rate_totals_across_calls(tmp_path):
    logger = _logger(tmp_path)
    logger.log_call(
        model_id="test-model",
        input_tokens=300_000,
        output_tokens=0,
        cached_input_tokens=100_000,
    )
    logger.log_call(
        model_id="test-model",
        input_tokens=100_000,
        output_tokens=0,
        cached_input_tokens=300_000,
    )
    # 400k fresh input, 400k cache reads across the two calls
    # hit rate = cache_reads / input_tokens = 400k / 400k = 1.0
    assert logger.total_input_tokens == 400_000
    assert logger.total_cached_input_tokens == 400_000
    assert logger.cache_hit_rate == 1.0


def test_per_negotiation_aggregation(tmp_path):
    logger = _logger(tmp_path)
    logger.log_call(
        model_id="test-model",
        input_tokens=1000,
        output_tokens=500,
        cached_input_tokens=0,
        negotiation_id="neg_A",
    )
    logger.log_call(
        model_id="test-model",
        input_tokens=200,
        output_tokens=100,
        cached_input_tokens=800,
        negotiation_id="neg_A",
    )
    logger.log_call(
        model_id="test-model",
        input_tokens=1000,
        output_tokens=1000,
        cached_input_tokens=0,
        negotiation_id="neg_B",
    )
    a = logger.per_negotiation("neg_A")
    assert a["calls"] == 2
    assert a["input_tokens"] == 1200
    assert a["output_tokens"] == 600
    assert a["cached_input_tokens"] == 800
    assert a["cost_usd"] > 0
    b = logger.per_negotiation("neg_B")
    assert b["calls"] == 1
    assert b["input_tokens"] == 1000


def test_run_cap_blocks_over_budget_call(tmp_path):
    logger = _logger(tmp_path, run_cap=1.0)
    logger.log_call(model_id="test-model", input_tokens=100_000, output_tokens=0)  # 0.30 USD
    with pytest.raises(SpendCapExceeded):
        # 100k input + 100k output = 0.30 + 1.50 = 1.80, over the 1.0 cap
        logger.log_call(model_id="test-model", input_tokens=100_000, output_tokens=100_000)


def test_phase_a_cap_persists_across_logger_instances(tmp_path):
    logger1 = _logger(tmp_path, phase_cap=1.0)
    logger1.log_call(model_id="test-model", input_tokens=200_000, output_tokens=0)  # 0.60
    assert logger1.phase_a_total_usd == pytest.approx(0.60)

    logger2 = _logger(tmp_path, phase_cap=1.0)
    # Restart run counter resets, but Phase A total is loaded from disk.
    assert logger2.run_total_usd == 0.0
    assert logger2.phase_a_total_usd == pytest.approx(0.60)
    with pytest.raises(SpendCapExceeded):
        logger2.log_call(model_id="test-model", input_tokens=200_000, output_tokens=0)  # +0.60 -> 1.20


def test_ledger_records_every_call(tmp_path):
    logger = _logger(tmp_path)
    logger.log_call(model_id="test-model", input_tokens=1000, output_tokens=1000, run_id="r1")
    logger.log_call(model_id="mock", input_tokens=10, output_tokens=10, run_id="r1")
    entries = [json.loads(l) for l in (tmp_path / "cost_log.jsonl").read_text().splitlines()]
    assert len(entries) == 2
    assert {e["model_id"] for e in entries} == {"test-model", "mock"}


def _hammer_worker(args):
    """Module-level so multiprocessing can pickle it (spawn start method)."""
    totals_path, ledger_path, n_calls, cap = args
    from negotiation.cost import CostLogger, SpendCapExceeded

    logger = CostLogger(
        ledger_path=ledger_path,
        totals_path=totals_path,
        phase_a_cap_usd=cap,
    )
    recorded = 0
    capped = 0
    for _ in range(n_calls):
        try:
            # 10k input tokens on Haiku = exactly 0.01 USD.
            logger.log_call(
                model_id="claude-haiku-4-5-20251001",
                input_tokens=10_000,
                output_tokens=0,
            )
            recorded += 1
        except SpendCapExceeded:
            capped += 1
    return recorded, capped


def test_concurrent_processes_do_not_lose_phase_a_updates(tmp_path):
    """2026-08-04 concurrency fix: with two parallel run chains writing the
    same totals file, every increment must survive (the old load-once,
    write-absolute pattern lost the sibling's spend, under-counting the
    global cap)."""
    import multiprocessing as mp

    totals = str(tmp_path / "totals.json")
    n_workers, n_calls = 4, 50
    jobs = [
        (totals, str(tmp_path / f"ledger_{i}.jsonl"), n_calls, None)
        for i in range(n_workers)
    ]
    with mp.get_context("spawn").Pool(n_workers) as pool:
        results = pool.map(_hammer_worker, jobs)
    assert all(r == (n_calls, 0) for r in results)
    import json as _json

    total = _json.loads(open(totals).read())["phase_a_total_usd"]
    assert total == pytest.approx(n_workers * n_calls * 0.01, abs=1e-9)


def test_concurrent_cap_is_jointly_enforced(tmp_path):
    """The Phase A cap must hold against the combined spend of concurrent
    writers: the on-disk total never exceeds the cap, from any process."""
    import multiprocessing as mp

    totals = str(tmp_path / "totals.json")
    cap = 1.00  # 4 workers x 50 calls x 0.01 = 2.00 attempted, cap at 1.00
    jobs = [
        (totals, str(tmp_path / f"ledger_{i}.jsonl"), 50, cap)
        for i in range(4)
    ]
    with mp.get_context("spawn").Pool(4) as pool:
        results = pool.map(_hammer_worker, jobs)
    import json as _json

    total = _json.loads(open(totals).read())["phase_a_total_usd"]
    assert total <= cap + 1e-9
    recorded = sum(r for r, _ in results)
    capped = sum(c for _, c in results)
    # Float accumulation may refuse the very last boundary call (conservative
    # direction): the cap's worth lands within one call, never over.
    assert recorded in (99, 100)
    assert recorded + capped == 200
    assert total >= cap - 0.02


def test_accounting_failure_preserves_the_ledger_record_and_fails_closed(tmp_path):
    """Review F2/F3: tokens are already spent by log_call time, so an
    accounting failure (corrupt totals file) must still append the ledger
    entry, then refuse further work rather than continuing on a stale total."""
    totals = tmp_path / "totals.json"
    ledger = tmp_path / "ledger.jsonl"
    logger = CostLogger(ledger_path=ledger, totals_path=totals)
    totals.write_text("{not json")
    with pytest.raises(RuntimeError, match="ledger entry was written"):
        logger.log_call(
            model_id="claude-haiku-4-5-20251001",
            input_tokens=10_000,
            output_tokens=0,
        )
    lines = [l for l in ledger.read_text().splitlines() if l.strip()]
    assert len(lines) == 1  # the audit record survived
    with pytest.raises(Exception):
        _ = logger.phase_a_total_usd  # and the total fails closed
