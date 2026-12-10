"""Pydantic v2 data models shared by all VeriClaim components."""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class SourceType(str, Enum):
    FORM = "form"
    IMAGE = "image"
    PDF = "pdf"
    AUDIO = "audio"
    CONTRACT = "contract"


class DecisionType(str, Enum):
    COVERED = "covered"
    NOT_COVERED = "not_covered"
    UNDETERMINED = "undetermined"


class Route(str, Enum):
    AUTOMATIC = "automatic"
    HUMAN_REVIEW = "human_review"
    FRAUD_REVIEW = "fraud_review"


class ConsistencyStatus(str, Enum):
    CONSISTENT = "consistent"
    AMBIGUOUS = "ambiguous"
    INCONSISTENT = "inconsistent"


class ErrorState(str, Enum):
    INVALID_INPUT = "invalid_input"
    LOW_QUALITY = "low_quality"
    EXTRACTION_FAILED = "extraction_failed"
    CITATION_INVALID = "citation_invalid"
    NEEDS_HUMAN_REVIEW = "needs_human_review"


AttachmentType = Literal["image", "pdf", "document", "audio", "unknown"]


# --- Claim input -----------------------------------------------------------


class Attachment(BaseModel):
    """A claim attachment; `path` is absolute and resolved."""

    type: AttachmentType = "unknown"
    path: str
    exists: bool = False
    declared_type: str | None = None  # type given in the source file, if any


class Incident(BaseModel):
    date: str
    type: str = "unknown"  # sample-claim format has no type
    description: str
    location: str | None = None


class Claim(BaseModel):
    """Normalized claim, built from either repository claim format."""

    claim_id: str
    policy_id: str
    domain: Literal["auto"] = "auto"
    declared_at: str | None = None
    incident: Incident
    estimated_amount_eur: float | None = None
    attachments: list[Attachment] = Field(default_factory=list)
    reported_by: str | None = None
    source_file: str | None = None  # name of the JSON file the claim came from
    raw: dict[str, Any] = Field(default_factory=dict)


# --- Policy and contract ---------------------------------------------------


class Policy(BaseModel):
    policy_id: str
    product: str
    effective_from: str | None = None  # None for an inline policy (sample-claim)
    effective_to: str | None = None
    coverage: list[str]
    deductible_eur: float


class ContractClause(BaseModel):
    clause_id: str = Field(pattern=r"^C-\d{2}$")
    title: str
    text: str


# --- EvidenceStore (mirrors contracts/evidence-store.schema.json) ----------


class Evidence(BaseModel):
    evidence_id: str = Field(pattern=r"^ev-[a-z0-9-]+$")
    source_type: SourceType
    source_ref: str | None = None
    claim: str
    confidence: float = Field(ge=0, le=1)
    attributes: dict[str, Any] = Field(default_factory=dict)


class FraudAssessment(BaseModel):
    score: float = Field(ge=0, le=1)
    signals: list[str] = Field(default_factory=list)


class Consistency(BaseModel):
    status: ConsistencyStatus
    issues: list[str] = Field(default_factory=list)


class EvidenceStore(BaseModel):
    claim_id: str
    domain: Literal["auto"] = "auto"
    evidences: list[Evidence] = Field(default_factory=list)
    fraud: FraudAssessment = Field(default_factory=lambda: FraudAssessment(score=0.0))
    consistency: Consistency = Field(
        default_factory=lambda: Consistency(status=ConsistencyStatus.CONSISTENT)
    )

    def add(self, evidence: Evidence) -> None:
        """Append an evidence; reject duplicate ids."""
        if evidence.evidence_id in self.ids():
            raise ValueError(f"Duplicate evidence_id: {evidence.evidence_id}")
        self.evidences.append(evidence)

    def get(self, evidence_id: str) -> Evidence | None:
        return next((e for e in self.evidences if e.evidence_id == evidence_id), None)

    def ids(self) -> set[str]:
        return {e.evidence_id for e in self.evidences}

    def to_contract_json(self) -> dict[str, Any]:
        """Dict conforming to contracts/evidence-store.schema.json."""
        return self.model_dump(mode="json", exclude_none=True)


# --- Errors and decision ---------------------------------------------------


class AgentError(BaseModel):
    agent: str
    state: ErrorState
    message: str
    details: dict[str, Any] = Field(default_factory=dict)


class Decision(BaseModel):
    """Final output, as described in RESULTS_EXPECTATIONS.md."""

    claim_id: str
    decision: DecisionType
    route: Route
    fraud_score: float | None = Field(default=None, ge=0, le=1)
    fraud_signals: list[str] = Field(default_factory=list)
    eligible_amount_eur: float | None = None
    citations: list[str] = Field(default_factory=list)
    confidence: float = Field(ge=0, le=1)
    needs_human_review: bool = False
    explanation: str = ""
    errors: list[AgentError] = Field(default_factory=list)
    missing_documents: list[str] = Field(default_factory=list)
