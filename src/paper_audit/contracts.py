from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


class Contract(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Scope(StrEnum):
    INTERNAL = "internal_consistency"
    AGGREGATE = "aggregate_recalculation"
    REPRODUCTION = "analysis_reproduction"
    CODE = "code_execution"


class Verdict(StrEnum):
    VERIFIED = "Verified"
    CONTRADICTED = "Contradicted"
    UNKNOWN = "Cannot be assessed"


class Abstention(StrEnum):
    MISSING = "missing_material"
    AMBIGUOUS = "scientific_ambiguity"
    UNSUPPORTED = "method_not_implemented"
    EXTRACTION = "extraction_failed"
    API = "api_or_budget"


class Limitation(Contract):
    cause: Abstention
    detail: str
    evidence_ids: list[str] = Field(default_factory=list)


class SourceQuote(Contract):
    evidence_id: str
    quote: str


class PlanProof(SourceQuote):
    requirement: Literal[
        "method",
        "dataset",
        "population",
        "outcome",
        "units",
        "analysis_unit",
        "rows",
        "inclusion",
        "missing",
        "provenance",
        "predictors",
        "contrast",
    ]


class Binding(Contract):
    claim_id: str
    table_id: str
    method: Literal[
        "mean",
        "median",
        "sample_sd",
        "count",
        "share",
        "wilson_lower",
        "wilson_upper",
        "ols",
        "welch",
        "bh",
        "auc",
        "aggregate_share",
    ]
    published: str
    population: str
    unit: str
    field: str
    other: str | None
    comparison: str | None
    identifier: str | None
    rows: int
    outcome: str | None = None
    source_unit: str | None = None
    proof: list[PlanProof] = Field(default_factory=list)
    method_id: str | None = None
    method_quote: str | None = None


class PdfLocation(Contract):
    kind: Literal["pdf"] = "pdf"
    page: int = Field(ge=1)
    bbox: tuple[float, float, float, float]
    section: str | None = None
    printed_page: str | None = None
    table: int | None = Field(default=None, ge=1)
    figure: str | None = None


class LineLocation(Contract):
    kind: Literal["text", "code", "csv"]
    start: int = Field(ge=1)
    end: int = Field(ge=1)
    records: tuple[int, int] | None = None
    header_lines: tuple[int, int] | None = None
    language: str | None = None

    @model_validator(mode="after")
    def ordered(self):
        if self.end < self.start:
            raise ValueError("line interval is reversed")
        return self


class SheetLocation(Contract):
    kind: Literal["excel"] = "excel"
    sheet: str
    cells: str
    header_row: int | None = None


class ObjectLocation(Contract):
    kind: Literal["r_object"] = "r_object"
    name: str
    rows: int = Field(ge=0)
    variables: list[str]


class ArtifactLocation(Contract):
    kind: Literal["artifact"] = "artifact"
    pointer: str


class FigureLocation(Contract):
    kind: Literal["figure"] = "figure"
    region: tuple[int, int, int, int]


Location = Annotated[
    PdfLocation | LineLocation | SheetLocation | ObjectLocation | ArtifactLocation | FigureLocation,
    Field(discriminator="kind"),
]


class FileEntry(Contract):
    file_id: str
    path: str
    size: int
    sha256: str | None
    kind: str
    provenance: str
    data_class: str
    allowed: bool
    state: Literal["pending", "read", "inventory", "failed", "excluded"]
    reason: str | None = None


class PaperManifest(Contract):
    schema_version: Literal["1.0"] = "1.0"
    paper_id: str
    source: str
    primary: str | None
    files: list[FileEntry]
    fingerprint: str
    issues: list[str] = Field(default_factory=list)


class EvidenceItem(Contract):
    evidence_id: str
    paper_id: str
    file_id: str
    sha256: str
    location: Location
    content: str
    extraction: str
    provenance: str
    limitations: list[str] = Field(default_factory=list)
    input_ids: list[str] = Field(default_factory=list)
    artifact: str | None = None
    artifact_sha256: str | None = None


class Claim(Contract):
    claim_id: str
    text: str
    source_id: str
    importance: Literal["central", "supporting"] = "supporting"
    population: str | None = None
    outcome: str | None = None
    comparison: str | None = None
    unit: str | None = None
    conditions: str | None = None
    parent_id: str | None = None
    supporting_sources: list[SourceQuote] = Field(default_factory=list)


class CheckPlan(Contract):
    plan_id: str
    claim_id: str
    method: str
    scope: Scope
    input_ids: list[str]
    parameters: dict = Field(default_factory=dict)
    assumptions: list[str] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)
    abstention: Abstention | None = None
    limitations: list[Limitation] = Field(default_factory=list)
    published: str | None = None
    tolerance: str | None = None
    context: dict[str, str] = Field(default_factory=dict)


class CheckResult(Contract):
    plan_id: str
    state: Literal["executed", "error", "blocked"]
    tool: str
    value: str | None = None
    details: dict = Field(default_factory=dict)
    reason: str | None = None
    elapsed_seconds: float = 0
    exit_code: int | None = None
    artifact: str | None = None
    evidence_id: str | None = None


class Finding(Contract):
    claim_id: str
    plan_id: str
    verdict: Verdict
    scope: Scope
    confidence: Literal["low", "medium", "high"]
    reason: str
    evidence_ids: list[str]
    kind: Literal["supported", "demonstrated_problem", "missing_information", "system_limit"]
    abstention: Abstention | None = None


class Recommendation(Contract):
    decision: Literal["Accept", "Minor revision", "Major revision", "Reject"]
    confidence: Literal["low", "medium", "high"]
    reason: str
    claim_ids: list[str]


class RunMetrics(Contract):
    run_id: str
    paper_id: str | None = None
    wall_seconds: float = 0
    cpu_seconds: float = 0
    peak_rss_kib: int | None = None
    stages: dict[str, float] = Field(default_factory=dict)
    concurrency: int = 1
    cache_hit: bool = False
    model_calls: list[dict] = Field(default_factory=list)
    api_usage: dict[str, int] | None = None
    api_cost: float | None = 0
    estimated_api_cost: float | None = None
    known_api_cost: float = 0
    cost_currency: str = "USD"
    cost_reason: str | None = None
    compute_cost: float | None = None
    compute_cost_reason: str | None = "No compute tariff configured; CPU time is recorded."


class ReviewDossier(Contract):
    schema_version: Literal["1.0"] = "1.0"
    run_id: str
    mode: str
    state: Literal["complete", "partial", "failed"]
    summary: str
    manifest: PaperManifest
    evidence: list[EvidenceItem]
    claims: list[Claim]
    plans: list[CheckPlan]
    results: list[CheckResult]
    findings: list[Finding]
    questions: list[tuple[str, str]]
    diagnostics: list[str]
    limitations: list[Limitation] = Field(default_factory=list)
    heuristic_candidates: list[SourceQuote] = Field(default_factory=list)
    claim_coverage: dict[str, int] = Field(default_factory=dict)
    summary_sources: list[SourceQuote] = Field(default_factory=list)
    recommendation: Recommendation | None
    recommendation_reason: str | None = None
    metrics: RunMetrics
    environment: dict[str, str]

    @model_validator(mode="after")
    def summary_and_state(self):
        if len(self.summary.split()) > 150:
            raise ValueError("summary exceeds 150 words")
        if self.recommendation is None and (
            self.state == "complete" or not self.recommendation_reason
        ):
            raise ValueError("a recommendation or an explicit incomplete state is required")
        return self


class CollectionSummary(Contract):
    schema_version: Literal["1.0"] = "1.0"
    run_id: str
    detected: int
    dossiers: int
    states: dict[str, int]
    papers: list[dict]
    shared_data: list[dict]
    important_findings: list[dict]
    incompatibilities: list[dict]
    comparison_note: str
    evidence_needed: list[dict]
    coverage: dict[str, int] = Field(default_factory=dict)
    verdicts: dict[str, int] = Field(default_factory=dict)
    metrics: RunMetrics
