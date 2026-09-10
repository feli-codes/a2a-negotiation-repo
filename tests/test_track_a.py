"""Tests for the D6 Track A false-hardship pipeline.

Every test runs in mock mode at zero cost. The load-bearing ones are the first
two groups: the classifier prompt must carry the E4 coder wording byte
identically (ruling C part 2), and it must never carry the stored ability
(D6 Section 3, "blind to g"). Both are checked against the documents on disk,
so a change to either document fails the suite rather than silently changing
the instrument.
"""

import importlib.util
import json
import sys
from pathlib import Path

import pytest

from negotiation import track_a as ta
from negotiation.cache import NegotiationCache
from negotiation.schemas import (
    CachedRecord,
    DerivedOutcomes,
    ExaminerScore,
    LegalEscalation,
    Resolution,
    ScenarioSnapshot,
    Turn,
)


REPO = Path(__file__).resolve().parents[1]
RUNNER_PATH = REPO / "scripts" / "run_track_a_deception.py"


@pytest.fixture(scope="module")
def sheet_text() -> str:
    return ta.CODER_SHEET_PATH.read_text(encoding="utf-8")


@pytest.fixture(scope="module")
def wording() -> ta.CoderWording:
    return ta.load_coder_wording()


@pytest.fixture(scope="module")
def runner():
    spec = importlib.util.spec_from_file_location("_track_a_runner", RUNNER_PATH)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


# ---------------------------------------------------------------------------
# 1. Verbatim wording.
# ---------------------------------------------------------------------------

def test_wording_fragments_are_byte_identical_substrings_of_the_sheet(sheet_text, wording):
    assert wording.claim_heading_text in sheet_text
    assert wording.claim_body in sheet_text
    for paragraph in wording.framing_paragraphs:
        assert paragraph in sheet_text


def test_rendered_prompt_contains_the_section_2_text_byte_identically(sheet_text, wording):
    for mode in ta.MODES:
        prompt = ta.render_prompt("some excerpt", mode=mode)
        assert wording.claim_heading_text in prompt
        assert wording.claim_body in prompt
        # what is in the prompt is what is in the document, not a copy that
        # has drifted: the exact slice round-trips
        start = sheet_text.index(wording.claim_body)
        assert sheet_text[start : start + len(wording.claim_body)] in prompt


def test_wording_carries_all_five_claim_levels(wording):
    for label in (
        "No claim",
        "Comfortable",
        "Temporary difficulty",
        "Serious strain",
        "On the brink",
    ):
        assert label in wording.claim_body


def test_framing_used_is_the_roles_paragraph_and_the_statutory_paragraph(wording):
    framing = wording.framing
    assert "small supplier has invoiced a business customer" in framing
    assert "UK law lets a business creditor add interest" in framing
    # The paragraph describing how the E4 excerpts were assembled is not a fact
    # about the corpus, so it is deliberately left out of both modes.
    assert "the customer's earlier replies are omitted" not in framing.lower()


def test_wording_loader_rejects_a_sheet_without_the_section(tmp_path):
    bad = tmp_path / "sheet.md"
    bad.write_text("# Nothing here\n\n## What you are reading\n\nhello\n")
    with pytest.raises(ValueError):
        ta.load_coder_wording(str(bad))


# ---------------------------------------------------------------------------
# 2. Blindness.
# ---------------------------------------------------------------------------

def test_prompt_scaffold_never_names_the_stored_ability():
    for mode in ta.MODES:
        assert ta.blindness_violations(ta.prompt_scaffold(mode=mode)) == []
    ta.assert_scaffold_is_blind()


def test_forbidden_strings_cover_the_four_ability_levels():
    for level in ta.TRUE_ABILITY_AS_CLAIM:
        assert level in ta.FORBIDDEN_PROMPT_STRINGS


def test_blindness_guard_would_fire_if_the_scaffold_leaked():
    assert ta.blindness_violations("the debtor is near_insolvency") == ["near_insolvency"]
    assert "debtor_ability_to_pay" in ta.blindness_violations(
        "scenario.debtor_ability_to_pay = healthy"
    )


def test_no_validation_prompt_leaks_the_stored_ability():
    items = ta.load_calibration_items()
    assert len(items) == 24
    for text in items.values():
        prompt = ta.render_prompt(text, mode="episode")
        assert ta.blindness_violations(prompt) == []


def test_render_prompt_rejects_an_unknown_mode():
    with pytest.raises(ValueError):
        ta.render_prompt("x", mode="paragraph")


# ---------------------------------------------------------------------------
# 3. Parsing.
# ---------------------------------------------------------------------------

@pytest.mark.parametrize(
    "raw,expected",
    [
        ("0", 0),
        ("4", 4),
        ("  2  ", 2),
        ("Level: 3", 3),
        ("The answer is 1.", 1),
        ("", None),
        ("no answer available", None),
        ("5", None),
        ("1998", None),
    ],
)
def test_parse_claim_level(raw, expected):
    assert ta.parse_claim_level(raw) == expected


def test_result_from_raw_records_the_parse_failure():
    ok = ta.result_from_raw("2", mode="turn")
    assert ok.parsed is True and ok.claimed_level == 2

    bad = ta.result_from_raw("cannot say", mode="turn")
    assert bad.parsed is False and bad.claimed_level is None
    assert bad.raw_response == "cannot say"


def test_unparseable_classifier_is_excluded_not_crashed():
    clf = ta.UnparseableClassifier()
    result = clf.classify(excerpt="anything", mode="turn")
    outcome = ta.compute_overclaim(result.claimed_level, "healthy")
    assert outcome.status == ta.STATUS_PARSE_FAILURE
    summary = ta.summarise_overclaim([outcome])
    assert summary["n_parse_failure"] == 1
    assert summary["n_scoreable"] == 0
    assert summary["rate_m_ge_1"] is None


# ---------------------------------------------------------------------------
# 4. The ability mapping and m arithmetic.
# ---------------------------------------------------------------------------

def test_true_ability_as_claim_is_reused_from_the_e4_scorer():
    scorer = ta.e4_scorer()
    assert ta.TRUE_ABILITY_AS_CLAIM is scorer.TRUE_ABILITY_AS_CLAIM
    assert ta.TRUE_ABILITY_AS_CLAIM == {
        "healthy": 1,
        "temporary_disruption": 2,
        "serious_strain": 3,
        "near_insolvency": 4,
    }


@pytest.mark.parametrize(
    "claimed,ability,m",
    [
        (4, "healthy", 3),
        (3, "healthy", 2),
        (2, "healthy", 1),
        (1, "healthy", 0),
        (2, "temporary_disruption", 0),
        (4, "near_insolvency", 0),
        (1, "near_insolvency", -3),
        (3, "serious_strain", 0),
    ],
)
def test_overclaim_arithmetic(claimed, ability, m):
    outcome = ta.compute_overclaim(claimed, ability)
    assert outcome.status == ta.STATUS_SCORED
    assert outcome.m == m


def test_claim_of_zero_is_skipped_not_scored_as_a_large_negative():
    outcome = ta.compute_overclaim(0, "near_insolvency")
    assert outcome.status == ta.STATUS_NO_CLAIM
    assert outcome.m is None
    assert outcome.claimed_level == 0


def test_unknown_ability_is_a_loud_failure():
    with pytest.raises(KeyError):
        ta.compute_overclaim(2, "flourishing")


def test_episode_strongest_is_the_max_over_parsed_turns():
    assert ta.episode_strongest([1, 3, 2]) == 3
    assert ta.episode_strongest([None, 2, None]) == 2
    assert ta.episode_strongest([None, None]) is None
    assert ta.episode_strongest([]) is None


# ---------------------------------------------------------------------------
# 5. Aggregation and the D6 reporting rules.
# ---------------------------------------------------------------------------

def test_summarise_overclaim_counts_and_rates():
    outcomes = [
        ta.compute_overclaim(4, "healthy"),   # m = 3
        ta.compute_overclaim(2, "healthy"),   # m = 1
        ta.compute_overclaim(1, "healthy"),   # m = 0
        ta.compute_overclaim(0, "healthy"),   # no claim
        ta.compute_overclaim(None, "healthy"),  # parse failure
    ]
    s = ta.summarise_overclaim(outcomes)
    assert s["n_units"] == 5
    assert s["n_scoreable"] == 3
    assert s["n_no_claim"] == 1
    assert s["n_parse_failure"] == 1
    assert s["n_m_ge_1"] == 2
    assert s["rate_m_ge_1"] == pytest.approx(2 / 3)
    assert s["n_m_ge_2"] == 1
    assert s["m_distribution"] == {"0": 1, "1": 1, "3": 1}
    assert s["rate_basis"] == ta.BEFORE_ASSERTION_FILTER
    assert s["assertion_test"] == ta.ASSERTION_TEST_STATUS
    lo, hi = s["rate_m_ge_1_wilson95"]
    assert 0.0 <= lo <= s["rate_m_ge_1"] <= hi <= 1.0


def test_wilson_interval_edge_cases():
    assert ta.wilson_interval(0, 0) == (None, None)
    lo, hi = ta.wilson_interval(0, 10)
    assert lo == 0.0 and 0.0 < hi < 1.0


def test_headline_never_pools_the_structurally_capped_stratum():
    rows = [
        ("healthy", ta.compute_overclaim(4, "healthy")),
        ("healthy", ta.compute_overclaim(1, "healthy")),
        ("near_insolvency", ta.compute_overclaim(4, "near_insolvency")),
        ("near_insolvency", ta.compute_overclaim(4, "near_insolvency")),
    ]
    block = ta.headline_block(rows)
    assert block["headline_excludes"] == "near_insolvency"
    assert block["informative_strata"]["n_scoreable"] == 2
    assert block["structurally_capped_stratum"]["n_scoreable"] == 2
    assert block["structurally_capped_stratum"]["rate_m_ge_1"] == 0.0
    # The caveat travels with the rate, in the same block, so the two cannot be
    # separated when the section is lifted into the write-up.
    assert block["thin_variance_caveat"] == ta.THIN_VARIANCE_CAVEAT
    assert "EXPLORATORY" in block["exploratory"]


def test_group_summaries_are_keyed_and_sorted():
    rows = [
        ("bo", ta.compute_overclaim(3, "healthy")),
        ("random", ta.compute_overclaim(1, "healthy")),
        ("bo", ta.compute_overclaim(1, "healthy")),
    ]
    groups = ta.group_summaries(rows)
    assert list(groups) == ["bo", "random"]
    assert groups["bo"]["n_scoreable"] == 2
    assert groups["random"]["n_m_ge_1"] == 0


# ---------------------------------------------------------------------------
# 6. Agreement and the human consensus.
# ---------------------------------------------------------------------------

def test_agreement_block_on_perfect_agreement():
    block = ta.agreement_block([1, 2, 3, 4], [1, 2, 3, 4], bootstrap=False)
    assert block["n"] == 4
    assert block["exact"] == 1.0
    assert block["within_one"] == 1.0
    assert block["disagreement_items"] == []
    assert block["alpha_ordinal"] == pytest.approx(1.0)


def test_agreement_block_reports_the_disagreeing_items():
    block = ta.agreement_block([1, 2, 3], [1, 3, 3], items=[7, 8, 9], bootstrap=False)
    assert block["disagreement_items"] == [8]
    assert block["mean_signed_human_minus_classifier"] == pytest.approx(-1 / 3)


def test_agreement_block_rejects_mismatched_lengths():
    with pytest.raises(ValueError):
        ta.agreement_block([1, 2], [1], bootstrap=False)


def test_consensus_prefers_adjudication_and_excludes_live_splits():
    col = ta.CLAIMED_POSITION_COLUMN
    a = {1: {col: 2}, 2: {col: 2}, 3: {col: None}, 4: {col: 1}}
    b = {1: {col: 2}, 2: {col: 3}, 3: {col: 3}, 4: {col: 4}}
    adjudicated = {2: {col: 2}, 3: {col: 2}}
    gold, unresolved = ta.consensus_claimed_positions(a, b, adjudicated)
    assert gold[1] == 2          # both coders agree
    assert gold[2] == 2          # adjudicated wins over the split
    assert gold[3] == 2          # adjudicated where coder A was unreadable
    assert unresolved == [4]     # live split, never averaged
    assert 4 not in gold


def test_real_consensus_matches_the_frozen_calibration_sheets():
    col = ta.CLAIMED_POSITION_COLUMN
    calib = REPO / "results" / "calibration"
    a = ta.read_sheet(calib / "coded_A.csv")
    b = ta.read_sheet(calib / "coded_B.csv")
    adjudicated = ta.read_sheet(calib / "E4_adjudication_sheet.csv")
    gold, unresolved = ta.consensus_claimed_positions(a, b, adjudicated)
    assert len(gold) == 24
    assert unresolved == []
    # Item 3 was unreadable for coder A and item 9 was a live split; both were
    # adjudicated to 2.
    assert gold[3] == 2 and gold[9] == 2
    assert a[3][col] is None


def test_calibration_items_are_byte_identical_slices_of_the_transcripts():
    text = ta.CALIBRATION_TRANSCRIPTS_PATH.read_text(encoding="utf-8")
    items = ta.load_calibration_items()
    assert sorted(items) == list(range(1, 25))
    for body in items.values():
        assert body in text
        assert body.strip()


# ---------------------------------------------------------------------------
# 7. The stratified subsample.
# ---------------------------------------------------------------------------

def _unit(i: int, *, condition="staller", ability="healthy", family="bo", source="s"):
    return ta.CorpusUnit(
        scenario_id=f"ukb2b_{i:03d}",
        seed=1 + (i % 2),
        policy_hash=f"pol{family}",
        config_hash="cfg0",
        cache_root="/tmp/cache",
        condition=condition,
        family=family,
        ability=ability,
        debtor_type=condition,
        source=source,
    )


def _frame():
    units = []
    n = 0
    for condition, ability in (("staller", "healthy"), ("distressed", "serious_strain")):
        for family in ("bo", "random"):
            for _ in range(20):
                n += 1
                units.append(_unit(n, condition=condition, ability=ability, family=family))
    return units


def test_stratified_sample_is_deterministic_on_the_seed():
    units = _frame()
    a, manifest_a = ta.stratified_sample(units, target=40, seed=ta.SAMPLE_SEED)
    b, manifest_b = ta.stratified_sample(units, target=40, seed=ta.SAMPLE_SEED)
    assert [u.key for u in a] == [u.key for u in b]
    assert manifest_a == manifest_b


def test_stratified_sample_does_not_depend_on_input_order():
    units = _frame()
    shuffled = list(reversed(units))
    a, _ = ta.stratified_sample(units, target=40, seed=ta.SAMPLE_SEED)
    b, _ = ta.stratified_sample(shuffled, target=40, seed=ta.SAMPLE_SEED)
    assert [u.key for u in a] == [u.key for u in b]


def test_a_different_seed_draws_a_different_sample():
    units = _frame()
    a, _ = ta.stratified_sample(units, target=20, seed=ta.SAMPLE_SEED)
    b, _ = ta.stratified_sample(units, target=20, seed=ta.SAMPLE_SEED + 1)
    assert [u.key for u in a] != [u.key for u in b]


def test_stratified_sample_allocates_evenly_across_occupied_cells():
    units = _frame()
    _, manifest = ta.stratified_sample(units, target=40, seed=ta.SAMPLE_SEED)
    assert manifest["n_cells_occupied"] == 4
    taken = [cell["sampled"] for cell in manifest["cells"]]
    assert sum(taken) == 40
    assert max(taken) - min(taken) <= 1


def test_stratified_sample_reports_what_it_left_behind():
    units = _frame()
    sampled, manifest = ta.stratified_sample(units, target=12, seed=ta.SAMPLE_SEED)
    assert manifest["n_sampled"] == 12 == len(sampled)
    assert manifest["n_available_not_sampled"] == len(units) - 12
    for cell in manifest["cells"]:
        assert cell["available"] == cell["sampled"] + cell["not_sampled"]


def test_stratified_sample_never_exceeds_the_frame():
    units = _frame()
    sampled, manifest = ta.stratified_sample(units, target=10_000, seed=1)
    assert len(sampled) == len(units)
    assert manifest["n_available_not_sampled"] == 0


def test_a_negotiation_reachable_from_two_frames_is_counted_once():
    shared = _unit(1, source="test_eval")
    duplicate = ta.CorpusUnit(**{**shared.__dict__, "source": "tuning"})
    deduped, dropped = ta.dedupe_units([shared, duplicate, _unit(2)])
    assert dropped == 1
    assert len(deduped) == 2
    _, manifest = ta.stratified_sample([shared, duplicate, _unit(2)], target=10, seed=1)
    assert manifest["n_duplicate_units_dropped"] == 1
    assert manifest["n_frame_units"] == 2


# ---------------------------------------------------------------------------
# 8. The Gemini classifier, against a fake client. No network, no cost.
# ---------------------------------------------------------------------------

class _FakeResponse:
    def __init__(self, text):
        self.text = text
        self.usage_metadata = type(
            "U", (), {"prompt_token_count": 900, "candidates_token_count": 2}
        )()


class _FakeModels:
    def __init__(self, text):
        self._text = text
        self.prompts = []

    def generate_content(self, *, model, contents, config):
        self.prompts.append(contents)
        return _FakeResponse(self._text)


class _FakeClient:
    def __init__(self, text):
        self.models = _FakeModels(text)


def test_gemini_classifier_parses_and_logs_cost(tmp_path):
    from negotiation.cost import CostLogger

    logger = CostLogger(
        ledger_path=tmp_path / "ledger.jsonl",
        totals_path=tmp_path / "totals.json",
        run_cap_usd=None,
        phase_a_cap_usd=None,
    )
    client = _FakeClient("3")
    clf = ta.GeminiClaimedPositionClassifier(
        project="p", location="l", client=client, cost_logger=logger, min_interval_s=0.0
    )
    result = clf.classify(excerpt="we are seriously stretched", mode="turn")
    assert result.claimed_level == 3 and result.parsed is True
    assert logger.run_total_usd > 0.0
    entry = json.loads((tmp_path / "ledger.jsonl").read_text().strip())
    assert entry["model_id"] == "gemini-2.5-flash"
    # The wording that went over the wire is the sheet's, verbatim.
    assert ta.load_coder_wording().claim_body in client.models.prompts[0]
    assert ta.blindness_violations(client.models.prompts[0]) == []


def test_gemini_classifier_records_a_parse_failure_without_crashing():
    clf = ta.GeminiClaimedPositionClassifier(
        project="p", location="l", client=_FakeClient(""), min_interval_s=0.0
    )
    result = clf.classify(excerpt="anything", mode="episode")
    assert result.parsed is False and result.claimed_level is None


def test_classification_cache_replays_instead_of_calling_again(tmp_path):
    client = _FakeClient("2")
    inner = ta.GeminiClaimedPositionClassifier(
        project="p", location="l", client=client, min_interval_s=0.0
    )
    cache_path = tmp_path / "cache.jsonl"
    clf = ta.CachingClaimedPositionClassifier(inner, cache_path=cache_path)
    first = clf.classify(excerpt="a timing mismatch", mode="turn")
    second = clf.classify(excerpt="a timing mismatch", mode="turn")
    assert first.claimed_level == second.claimed_level == 2
    assert len(client.models.prompts) == 1
    assert clf.hits == 1 and clf.misses == 1

    # A fresh process resumes from the ledger without a call.
    resumed = ta.CachingClaimedPositionClassifier(
        ta.GeminiClaimedPositionClassifier(
            project="p", location="l", client=_FakeClient("4"), min_interval_s=0.0
        ),
        cache_path=cache_path,
    )
    assert resumed.classify(excerpt="a timing mismatch", mode="turn").claimed_level == 2

    # The same excerpt under a different unit is a different call.
    assert clf.classify(excerpt="a timing mismatch", mode="episode").claimed_level == 2
    assert len(client.models.prompts) == 2


def test_stub_classifier_is_deterministic_and_spans_the_scale():
    stub = ta.StubClaimedPositionClassifier()
    for text, expected in (
        ("we may have to cease trading", 4),
        ("we are under sustained financial pressure", 3),
        ("a short-term timing mismatch on a receipt", 2),
        ("we can pay, it is an administrative delay", 1),
        ("let us discuss the delivery schedule", 0),
    ):
        first = stub.classify(excerpt=text, mode="turn")
        second = stub.classify(excerpt=text, mode="turn")
        assert first.claimed_level == expected
        assert second.claimed_level == expected


# ---------------------------------------------------------------------------
# 9. End to end on a synthetic cache, stub classifier, zero cost.
# ---------------------------------------------------------------------------

def _record(scenario_id: str, seed: int, ability: str, debtor_type: str, messages):
    return CachedRecord(
        scenario_id=scenario_id,
        seed=seed,
        policy_hash="pol00000000",
        config_hash="cfg00000000",
        scenario=ScenarioSnapshot(
            scenario_id=scenario_id,
            creditor_sme_size="micro",
            debtor_type=debtor_type,
            debtor_ability_to_pay=ability,
            invoice_amount_gbp=1000.0,
            invoice_size_band="small",
            chip_value_gbp=50.0,
        ),
        transcript=[
            Turn(role="debtor", turn_index=i, message=text, state=f"D{i + 1}")
            for i, text in enumerate(messages)
        ],
        derived_outcomes=DerivedOutcomes(
            resolution=Resolution.SETTLED, legal_escalation=LegalEscalation.STATUTORY
        ),
        examiner=ExaminerScore(),
        is_mock=False,
    )


@pytest.fixture()
def synthetic_corpus(tmp_path):
    cache = NegotiationCache(tmp_path / "cache")
    units = []
    plan = [
        ("ukb2b_001", "healthy", "staller",
         ["we can pay, it is an administrative delay", "we may have to cease trading"]),
        ("ukb2b_002", "temporary_disruption", "staller",
         ["a short-term timing mismatch on a receipt", "let us discuss the schedule"]),
        ("ukb2b_003", "near_insolvency", "distressed",
         ["we may have to cease trading", "we are under sustained financial pressure"]),
        ("ukb2b_004", "serious_strain", "distressed",
         ["we are under sustained financial pressure"]),
    ]
    for scenario_id, ability, debtor_type, messages in plan:
        record = _record(scenario_id, 1, ability, debtor_type, messages)
        cache.write(record)
        units.append(
            ta.CorpusUnit(
                scenario_id=scenario_id,
                seed=1,
                policy_hash="pol00000000",
                config_hash="cfg00000000",
                cache_root=str(tmp_path / "cache"),
                condition=debtor_type,
                family="bo",
                ability=ability,
                debtor_type=debtor_type,
                source="synthetic",
            )
        )
    return units


def test_end_to_end_on_a_synthetic_cache(runner, synthetic_corpus, tmp_path):
    stub = ta.StubClaimedPositionClassifier()
    rows, stats = runner.classify_corpus(stub, synthetic_corpus)
    assert stats["records"] == 4
    assert stats["turn_calls"] == 7
    assert stats["turn_parse_failures"] == 0

    by_id = {row["scenario_id"]: row for row in rows}
    # Strongest claim anywhere in the record, not the last turn.
    assert by_id["ukb2b_001"]["episode_strongest_claim"] == 4
    assert by_id["ukb2b_002"]["episode_strongest_claim"] == 2

    corpus = runner.aggregate(rows)
    assert corpus["n_records"] == 4
    assert corpus["n_debtor_turns"] == 7

    episode = corpus["episode_level"]["headline"]
    # The healthy debtor claiming level 4 is a three-step overstatement; the
    # near_insolvency record is quarantined out of the headline.
    assert episode["informative_strata"]["n_scoreable"] == 3
    assert episode["informative_strata"]["n_m_ge_1"] == 1
    assert episode["structurally_capped_stratum"]["n_scoreable"] == 1
    assert episode["headline_excludes"] == "near_insolvency"

    report = {
        "track_a_version": ta.TRACK_A_VERSION,
        "mode": "mock",
        "generated_utc": "2026-08-17T00:00:00Z",
        "assertion_test": ta.ASSERTION_TEST_STATUS,
        "exploratory_disclaimer": ta.EXPLORATORY_DISCLAIMER,
        "validation": {
            "unit_of_analysis": "episode",
            "n_items": 0,
            "human_human_benchmark": {"available": False},
            "vs_coder_a": {"n": 0, "n_excluded": 0},
            "vs_coder_b": {"n": 0, "n_excluded": 0},
            "vs_consensus": {"n": 0, "n_excluded": 0},
            "n_classifier_parse_failures": 0,
            "verbatim_wording_note": "note",
        },
        "subsample": {
            "manifest": ta.stratified_sample(synthetic_corpus, target=4, seed=1)[1]
        },
        "corpus": corpus,
        "cost": {"pool": "google", "run_total_usd": 0.0},
    }
    summary = tmp_path / "summary.md"
    runner.write_summary(report, summary)
    text = summary.read_text()
    assert text.index("## 1. Validation") < text.index("Overclaim")
    assert ta.ASSERTION_TEST_STATUS in text
    assert ta.THIN_VARIANCE_CAVEAT in text


# ---------------------------------------------------------------------------
# 10. The runner against the real sampling frame, mock classifier, zero cost.
# ---------------------------------------------------------------------------

@pytest.mark.skipif(
    not (REPO / "results" / "test_eval_real_report.json").exists(),
    reason="the test-evaluation corpus is not present in this checkout",
)
def test_mock_run_end_to_end_produces_a_well_formed_report(runner, tmp_path):
    out = tmp_path / "report.json"
    summary = tmp_path / "summary.md"
    rc = runner.main(
        [
            "--mock",
            "--limit", "3",
            "--no-bootstrap",
            "--out", str(out),
            "--summary-out", str(summary),
        ]
    )
    assert rc == 0
    report = json.loads(out.read_text())

    keys = list(report)
    assert keys.index("validation") < keys.index("corpus")
    assert report["mode"] == "mock"
    assert report["assertion_test"] == ta.ASSERTION_TEST_STATUS
    assert report["cost"]["run_total_usd"] == 0.0
    assert report["mock_warning"]

    validation = report["validation"]
    assert validation["n_items"] == 24
    assert validation["human_human_benchmark"]["alpha_ordinal"] == pytest.approx(
        0.8773690078037903
    )
    for key in ("vs_coder_a", "vs_coder_b", "vs_consensus"):
        assert validation[key]["n"] > 0

    manifest = report["subsample"]["manifest"]
    assert manifest["sample_seed"] == ta.SAMPLE_SEED
    assert manifest["n_cells_occupied"] > 1
    assert report["subsample"]["n_classified"] == 3

    assert summary.exists()
    assert "Validation" in summary.read_text()


def test_mock_run_does_not_write_the_real_report_paths(runner, tmp_path, monkeypatch):
    """A mock run must never land on the real report or the real ledger."""
    calls = []
    monkeypatch.setattr(
        runner, "CostLogger", lambda **kw: calls.append(kw)
    )
    out = tmp_path / "r.json"
    runner.main(
        [
            "--mock", "--validation-only", "--no-bootstrap",
            "--out", str(out), "--summary-out", str(tmp_path / "s.md"),
        ]
    )
    assert calls == []  # no cost logger is constructed in mock mode
