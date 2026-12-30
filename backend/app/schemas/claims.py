"""Schemas for checking README claims against the code."""

from typing import Literal

from pydantic import BaseModel, Field

ModelVerdict = Literal["verified", "partly_true", "not_found", "contradicted"]
Verdict = Literal["verified", "partly_true", "not_found", "contradicted", "not_enough_evidence"]
Level = Literal["low", "medium", "high"]


# --- What Gemini returns -----------------------------------------------------

class ExtractedClaim(BaseModel):
    claim: str = Field(description="One specific, checkable statement the README makes about the project.")
    search_terms: list[str] = Field(
        default_factory=list,
        description="Up to 8 identifiers, library names or keywords likely to appear in code implementing it.",
    )


class ExtractedClaims(BaseModel):
    claims: list[ExtractedClaim] = Field(default_factory=list)


class ModelEvidence(BaseModel):
    path: str = Field(description="File path exactly as given in the excerpt header.")
    quote: str = Field(description="1 to 3 consecutive lines copied exactly from that file.")


class ModelFinding(BaseModel):
    claim_id: int
    # Required, and before the verdict: when optional, the model often left the quotes out.
    evidence: list[ModelEvidence] = Field(description="Quotes that prove the verdict. Empty only for not_found.")
    verdict: ModelVerdict
    explanation: str = Field(description="One or two plain sentences explaining the verdict.")
    fix: str = Field(default="", description="Concrete next step. Empty when verified.")
    impact: Level = "medium"
    effort: Level = "medium"


class ModelFindings(BaseModel):
    findings: list[ModelFinding] = Field(default_factory=list)


# --- What the API returns ----------------------------------------------------

class Evidence(BaseModel):
    path: str
    start_line: int
    end_line: int
    quote: str


class Finding(BaseModel):
    claim: str
    verdict: Verdict
    explanation: str
    evidence: list[Evidence] = Field(default_factory=list)
    fix: str = ""
    impact: Level = "medium"
    effort: Level = "medium"


class ClaimReport(BaseModel):
    readme_path: str
    findings: list[Finding] = Field(default_factory=list)
    top_fixes: list[int] = Field(default_factory=list, description="Indexes into findings, best first.")
    rejected_citations: int = Field(
        default=0, description="Quotes from the model that were not found in the code and were removed."
    )


class ClaimReportResponse(BaseModel):
    project_id: str
    model: str
    cached: bool = False
    report: ClaimReport
