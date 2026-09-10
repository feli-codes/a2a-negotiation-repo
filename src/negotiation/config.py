"""Weights and run-config loading.

Weights live in one versioned file, which is the pre-registration artefact.
w_rel is stored as a sweep with a central value; the active sweep point is set
on `creditor.w_rel` before scoring, so re-scoring at a different w_rel means
calling `score` with a copy carrying a different `creditor.w_rel`.
"""

from __future__ import annotations

from pathlib import Path
from typing import Mapping, Optional

from pydantic import BaseModel, ConfigDict


class CreditorWeights(BaseModel):
    model_config = ConfigDict(extra="forbid")
    a_t_by_size: dict[str, float]
    a_c: float
    w_rel_sweep: list[float]
    w_rel_central: float
    w_rel: Optional[float] = None


class DebtorWeights(BaseModel):
    model_config = ConfigDict(extra="forbid")
    b_t_by_type: dict[str, float]
    b_c: float
    p_ccj_by_ability: dict[str, float]


class Horizon(BaseModel):
    model_config = ConfigDict(extra="forbid")
    d_max_days: int


class BATNACreditor(BaseModel):
    model_config = ConfigDict(extra="forbid")
    note: str = ""
    delta_court: float
    c_court_by_size_band: dict[str, float]
    p_enforce_by_ability: dict[str, float]


class Weights(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: int
    weights_version: str
    status: str
    source: str
    note: str = ""
    creditor: CreditorWeights
    debtor: DebtorWeights
    horizon: Horizon
    batna_court_days: dict[str, int]
    batna_creditor: BATNACreditor


def load_weights(path: str | Path) -> Weights:
    return Weights.model_validate_json(Path(path).read_text())


def with_w_rel(weights: Weights, value: float) -> Weights:
    new = weights.model_copy(deep=True)
    new.creditor.w_rel = value
    return new


def with_overrides(weights: Weights, overrides: Mapping[str, object]) -> Weights:
    """A deep copy of `weights` with fields replaced by dotted attribute path.

    Exists for the design section 3.3 BATNA sensitivity re-scoring, which
    evaluates the reward under perturbed court-fallback parameters without
    editing config/weights.json. The frozen weights file is never touched: this
    returns a new in-memory object and leaves `weights` as it was.

    A path must resolve to an existing field, since the models are
    extra="forbid" and a typo would otherwise be a silent no-op. Whole dict
    fields are replaced wholesale, for example:

        with_overrides(w, {"batna_creditor.delta_court": 1.2})
        with_overrides(w, {"batna_creditor.p_enforce_by_ability": {...}})
    """
    new = weights.model_copy(deep=True)
    for path, value in overrides.items():
        parts = path.split(".")
        target: object = new
        for i, part in enumerate(parts[:-1]):
            if not isinstance(target, BaseModel) or part not in type(target).model_fields:
                raise ValueError(
                    f"with_overrides: unknown path {path!r}; "
                    f"{'.'.join(parts[:i + 1])!r} is not a field of "
                    f"{type(target).__name__}"
                )
            target = getattr(target, part)
        leaf = parts[-1]
        if not isinstance(target, BaseModel) or leaf not in type(target).model_fields:
            raise ValueError(
                f"with_overrides: unknown path {path!r}; {leaf!r} is not a field "
                f"of {type(target).__name__}"
            )
        setattr(target, leaf, value)
    # Pydantic does not validate on assignment, so re-validate once at the end:
    # an override violating a field's declared type, such as a fractional value
    # in the int-typed batna_court_days, must fail here rather than travel into
    # the reward as a silently wrong number.
    return Weights.model_validate(new.model_dump())


class RunConfig(BaseModel):
    """Everything a real run needs to lock a config_hash.

    `debtor_policy_version` pins the Step 1 fixed-debtor opponent in every
    cached record.
    """

    model_config = ConfigDict(extra="forbid")
    negotiator_model_id: str
    examiner_model_id: str
    prompt_versions: dict[str, str]
    round_limit: int
    reasoning_mode: str
    fragment_set_version: str
    debtor_policy_version: str
    examiner_enabled: bool = False
