from negotiation.c6_prefixes import build_baseline_prefixes
from negotiation.cache import NegotiationCache
from negotiation.mock_client import MockClient


def _exploding_factory():
    raise AssertionError("baseline should resume from cache, not regenerate")


def test_build_baseline_prefixes_resumes_from_cache(tmp_path, benchmark_scenarios):
    cache = NegotiationCache(tmp_path / "cache")
    scenarios = benchmark_scenarios[:2]

    first = build_baseline_prefixes(
        scenarios=scenarios, client_factory=MockClient, client_kind="mock",
        seed=7, cache=cache,
    )

    # client_kind bypasses the factory, so resuming from cache never calls it.
    second = build_baseline_prefixes(
        scenarios=scenarios, client_factory=_exploding_factory, client_kind="mock",
        seed=7, cache=cache,
    )

    assert first.coverage() == second.coverage()
    for key, prefix in first.prefixes.items():
        assert second.prefixes[key].dialogue == prefix.dialogue
        assert second.prefixes[key].available == prefix.available


def test_build_baseline_prefixes_without_cache_regenerates(tmp_path, benchmark_scenarios):
    # No cache supplied: the resume path is inert and generation still works.
    prefixes = build_baseline_prefixes(
        scenarios=benchmark_scenarios[:1], client_factory=MockClient, client_kind="mock",
        seed=3, cache=None
    )
    assert prefixes.prefixes
