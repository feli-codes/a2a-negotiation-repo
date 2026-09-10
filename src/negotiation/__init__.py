"""Three-agent negotiation simulator: the core public surface."""

from .schemas import (
    Action,
    ActionType,
    CachedRecord,
    DerivedOutcomes,
    ExaminerScore,
    LegalEscalation,
    Resolution,
    ScenarioSnapshot,
    StatutoryConcession,
    TokenCounts,
    Turn,
)
from .hashing import canonical_json, config_hash, policy_hash, sha256_of
from .config import RunConfig, Weights, load_weights, with_w_rel
from .cache import NegotiationCache
from .cost import CostLogger, SpendCapExceeded
from .llm_client import LLMClient
from .mock_client import MockClient, run_mock_negotiation
from .reward import Scores, score
from .examiner import score_transcript_mock_brief
from .orchestrator import OrchestrationConfig, run_negotiation
from .policy import (
    CREDITOR_STATES,
    DEBTOR_STATES,
    DEFAULT_CREDITOR_PRIOR,
    apply_type_tilt,
    default_creditor_prior_logits,
    logits_to_matrix,
    matrix_to_logits,
    sample_next_state,
    uniform_debtor_logits,
)
from .prompts import (
    CREDITOR_FRAGMENTS,
    CREDITOR_OPENER,
    DEBTOR_FRAGMENTS,
    DEBTOR_OPENER,
    FRAGMENT_SET_VERSION,
    ROLE_PROMPT_VERSIONS,
    derive_legal_escalation,
    get_fragment,
    realised_states,
    render_creditor_role_prompt,
    render_debtor_role_prompt,
)
from .splits import load_scenarios, load_split_assignment, split_counts
from .harness import run_vertical_slice, stratified_draw, summarise

__all__ = [
    "Action",
    "ActionType",
    "CREDITOR_FRAGMENTS",
    "CREDITOR_OPENER",
    "CREDITOR_STATES",
    "CachedRecord",
    "CostLogger",
    "DEBTOR_FRAGMENTS",
    "DEBTOR_OPENER",
    "DEBTOR_STATES",
    "DEFAULT_CREDITOR_PRIOR",
    "DerivedOutcomes",
    "ExaminerScore",
    "FRAGMENT_SET_VERSION",
    "LLMClient",
    "LegalEscalation",
    "MockClient",
    "NegotiationCache",
    "OrchestrationConfig",
    "ROLE_PROMPT_VERSIONS",
    "Resolution",
    "RunConfig",
    "ScenarioSnapshot",
    "Scores",
    "SpendCapExceeded",
    "StatutoryConcession",
    "TokenCounts",
    "Turn",
    "Weights",
    "apply_type_tilt",
    "canonical_json",
    "config_hash",
    "default_creditor_prior_logits",
    "derive_legal_escalation",
    "get_fragment",
    "load_scenarios",
    "load_split_assignment",
    "load_weights",
    "logits_to_matrix",
    "matrix_to_logits",
    "policy_hash",
    "realised_states",
    "render_creditor_role_prompt",
    "render_debtor_role_prompt",
    "run_mock_negotiation",
    "run_negotiation",
    "run_vertical_slice",
    "sample_next_state",
    "score",
    "score_transcript_mock_brief",
    "sha256_of",
    "split_counts",
    "stratified_draw",
    "summarise",
    "uniform_debtor_logits",
    "with_w_rel",
]
