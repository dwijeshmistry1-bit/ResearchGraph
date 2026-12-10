from typing import Any, Literal
from pydantic import BaseModel, Field


NodeType = Literal["paper", "question", "concept", "note", "insight", "cluster"]
RelationType = Literal[
    "supports",
    "contradicts",
    "extends",
    "answers",
    "mentions",
    "uses_method",
    "related_to",
]


class WorkspaceCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: str = Field(default="", max_length=500)


class WorkspaceOut(BaseModel):
    id: str
    name: str
    description: str
    created_at: str
    updated_at: str


class CanvasNodeCreate(BaseModel):
    node_type: NodeType
    title: str = Field(..., min_length=1, max_length=300)
    ref_id: str | None = None
    content: dict[str, Any] = Field(default_factory=dict)
    pos_x: float = 120.0
    pos_y: float = 120.0
    cluster_id: str | None = None
    pinned: bool = False


class CanvasNodeUpdate(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=300)
    content: dict[str, Any] | None = None
    pos_x: float | None = None
    pos_y: float | None = None
    cluster_id: str | None = None
    pinned: bool | None = None


class CanvasNodeOut(BaseModel):
    id: str
    workspace_id: str
    node_type: NodeType
    ref_id: str | None
    title: str
    content: dict[str, Any]
    pos_x: float
    pos_y: float
    cluster_id: str | None
    pinned: bool
    created_at: str
    updated_at: str


class CanvasEdgeCreate(BaseModel):
    source_node_id: str
    target_node_id: str
    relation_type: RelationType = "related_to"
    weight: float = Field(default=1.0, ge=0.0, le=1.0)
    evidence_text: str = Field(default="", max_length=2000)
    evidence_chunk_id: str | None = None
    source_reference: str = Field(default="", max_length=300)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)
    created_by: Literal["user", "agent"] = "user"


class CanvasEdgeUpdate(BaseModel):
    relation_type: RelationType | None = None
    weight: float | None = Field(default=None, ge=0.0, le=1.0)
    evidence_text: str | None = Field(default=None, max_length=2000)
    evidence_chunk_id: str | None = None
    source_reference: str | None = Field(default=None, max_length=300)
    confidence: float | None = Field(default=None, ge=0.0, le=1.0)


class CanvasEdgeOut(BaseModel):
    id: str
    workspace_id: str
    source_node_id: str
    target_node_id: str
    relation_type: RelationType
    weight: float
    evidence_text: str
    evidence_chunk_id: str | None
    source_reference: str
    confidence: float | None
    created_by: Literal["user", "agent"]
    created_at: str


class ClusterOut(BaseModel):
    id: str
    workspace_id: str
    label: str
    summary: str
    color: str
    created_at: str


class CanvasStateOut(BaseModel):
    workspace: WorkspaceOut
    nodes: list[CanvasNodeOut]
    edges: list[CanvasEdgeOut]
    clusters: list[ClusterOut]


class PaperChunkOut(BaseModel):
    id: str
    section_name: str
    page_num: int
    chunk_index: int
    text: str


class AnalysisCitationOut(BaseModel):
    chunk_id: str
    page_num: int
    section_name: str
    quote: str


class AnalysisItemOut(BaseModel):
    text: str
    citations: list[AnalysisCitationOut] = Field(default_factory=list)
    is_heuristic: bool = True


class PaperExtractionOut(BaseModel):
    mode: Literal["local_heuristic", "llm"]
    needs_review: bool = True
    disclaimer: str
    analysis_depth: Literal["full_text", "abstract_only"]
    analyzed_at: str
    model: str | None = None
    methodology: list[AnalysisItemOut] = Field(default_factory=list)
    datasets: list[AnalysisItemOut] = Field(default_factory=list)
    metrics: list[AnalysisItemOut] = Field(default_factory=list)
    findings: list[AnalysisItemOut] = Field(default_factory=list)
    limitations: list[AnalysisItemOut] = Field(default_factory=list)
    unavailable_categories: list[str] = Field(default_factory=list)
    warning: str = ""


class PaperAnalyzeRequest(BaseModel):
    mode: Literal["auto", "local", "llm"] = "auto"
    force: bool = False


class PaperOut(BaseModel):
    id: str
    workspace_id: str
    source_type: Literal["discovered", "uploaded"]
    analysis_depth: Literal["full_text", "abstract_only"]
    doi: str | None
    arxiv_id: str | None
    s2_id: str | None = None
    openalex_id: str | None = None
    oa_url: str | None = None
    file_hash: str | None
    title: str
    authors: list[str]
    year: int | None
    venue: str
    citation_count: int = 0
    page_count: int
    raw_abstract: str
    status: str
    created_at: str
    extraction: PaperExtractionOut | None = None
    chunks: list[PaperChunkOut] = Field(default_factory=list)


class PaperUploadResponse(BaseModel):
    paper: PaperOut
    node: CanvasNodeOut
    deduplicated: bool = False


DiscoverySourceName = Literal["openalex", "semantic_scholar", "arxiv"]


class DiscoveryRequest(BaseModel):
    query: str = Field(..., min_length=2, max_length=500)
    sources: list[DiscoverySourceName] = Field(
        default_factory=lambda: ["openalex", "semantic_scholar", "arxiv"]
    )
    max_per_source: int = Field(default=8, ge=1, le=20)
    question_node_id: str | None = None
    use_cache: bool = True


class SourceStatusOut(BaseModel):
    source: DiscoverySourceName
    status: Literal["ok", "cached", "rate_limited", "error"]
    count: int = 0
    message: str = ""


class DiscoveryCandidateOut(BaseModel):
    id: str
    run_id: str
    doi: str | None
    arxiv_id: str | None
    s2_id: str | None
    openalex_id: str | None
    title: str
    authors: list[str]
    year: int | None
    venue: str
    citation_count: int
    oa_url: str | None
    landing_url: str | None
    raw_abstract: str
    sources_found: list[str]
    relevance_score: float
    match_reasons: list[str]
    review_status: Literal["pending", "added", "dismissed"]
    imported_paper_id: str | None = None


class DiscoveryRunOut(BaseModel):
    id: str
    workspace_id: str
    question_node_id: str | None
    query_prompt: str
    sources: list[str]
    source_statuses: list[SourceStatusOut]
    result_count: int
    status: str
    created_at: str
    candidates: list[DiscoveryCandidateOut]


class DiscoveryImportRequest(BaseModel):
    candidate_ids: list[str] = Field(..., min_length=1)
    fetch_oa_pdf: bool = True
    connect_to_question: bool = True


class DiscoveryImportItemOut(BaseModel):
    candidate_id: str
    paper: PaperOut
    node: CanvasNodeOut
    deduplicated: bool = False
    pdf_fetched: bool = False
    warning: str = ""


class DiscoveryImportResponse(BaseModel):
    imported: list[DiscoveryImportItemOut]
    edges_created: list[CanvasEdgeOut]

