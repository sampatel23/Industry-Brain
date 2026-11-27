"""
Shared data models used across the RAG pipeline.

- Pydantic models for API request/response boundaries.
- Dataclasses for internal pipeline data (lighter, no serialization overhead).
"""

from __future__ import annotations

import enum
from dataclasses import dataclass, field
from uuid import UUID

from pydantic import BaseModel


# ── Enums ────────────────────────────────────────────────────────

class Intent(str, enum.Enum):
    FAULT_DIAGNOSIS = "fault_diagnosis"
    MAINTENANCE = "maintenance"
    SOP_LOOKUP = "sop_lookup"
    REGULATION = "regulation"
    NAVIGATION = "navigation"
    GENERAL = "general"


class DocumentType(str, enum.Enum):
    OEM = "OEM"
    SOP = "SOP"
    PID = "PID"
    FACTORIES_ACT = "FACTORIES_ACT"
    MAINTENANCE = "MAINTENANCE"


# ── Internal Pipeline Dataclasses ────────────────────────────────

@dataclass
class Chunk:
    """A single chunk produced by the PDF chunker."""
    text: str
    page_number: int
    source_file: str
    chunk_index: int


@dataclass
class VectorChunk:
    """A chunk returned from pgvector similarity search."""
    id: str
    document_id: str
    chunk_text: str
    page_number: int | None = None
    document_type: str | None = None
    source_file: str | None = None
    similarity: float = 1.0


@dataclass
class FaultEvent:
    """A fault event from the knowledge graph."""
    id: str
    event_date: str | None
    description: str | None
    resolution: str | None
    maintenance_log_id: str | None
    document_id: str | None
    source_file: str | None = None


@dataclass
class ProcedureInfo:
    """A procedure node from the knowledge graph."""
    id: str
    summary: str | None
    document_id: str | None
    page_number: int | None
    source_file: str | None = None


@dataclass
class RegulatoryRuleInfo:
    """A regulatory rule node from the knowledge graph."""
    id: str
    clause_ref: str | None
    summary: str | None
    document_id: str | None
    page_number: int | None
    source_file: str | None = None


@dataclass
class AssetInfo:
    """An asset node from the knowledge graph, including bbox coordinates."""
    tag: str
    symbol_class: str | None
    workspace_id: str
    # Coordinates come from assets_registry, not the graph node itself.
    # They're fetched separately from Postgres for the diagram highlight.


@dataclass
class HighlightCoordinates:
    """Bounding box for the P&ID diagram highlight overlay."""
    document_id: str
    asset_tag: str
    bbox_x: float
    bbox_y: float
    bbox_width: float
    bbox_height: float
    page_number: int | None
    image_width: int | None
    image_height: int | None
    symbol_class: str | None = None
    confidence: float | None = None
    detector_model: str | None = None
    association_score: float | None = None
    page_image_url: str | None = None


@dataclass
class DetectedSymbol:
    """A single symbol detected on a P&ID diagram (YOLO or Faster R-CNN)."""
    symbol_class: str       # Merged 16-class taxonomy label
    raw_class: str          # Original class name before merging
    confidence: float       # 0–1 detection confidence
    bbox_x: float           # Normalized top-left x (0–1)
    bbox_y: float           # Normalized top-left y (0–1)
    bbox_width: float       # Normalized width (0–1)
    bbox_height: float      # Normalized height (0–1)
    image_width: int        # Original image width in pixels
    image_height: int       # Original image height in pixels
    asset_tag: str = ""             # Populated only when matched via association
    detector_model: str = ""        # "fasterrcnn" | "yolo"
    ocr_text: str = ""              # Raw or candidate OCR text
    ocr_confidence: float = 0.0     # Recognition confidence (0–1)
    association_score: float = 0.0  # Spatial symbol-tag candidate score (0–1)
    association_status: str = ""    # "matched" | "ambiguous" | "unmatched"


@dataclass
class TextRegion:
    """A text region detected on a P&ID diagram and recognized via PaddleOCR."""
    bbox_x: float            # Normalized top-left x (0–1)
    bbox_y: float            # Normalized top-left y (0–1)
    bbox_width: float        # Normalized width (0–1)
    bbox_height: float       # Normalized height (0–1)
    pixel_bbox: tuple[int, int, int, int] = (0, 0, 0, 0)  # (x1, y1, x2, y2)
    raw_text: str = ""
    normalized_tag: str = ""
    is_tag_pattern: bool = False
    det_confidence: float = 0.0
    ocr_confidence: float = 0.0
    recognition_engine: str = "paddleocr"


@dataclass
class PIDProcessingResult:
    """Structured result from the full P&ID CV pipeline on one page/image."""
    detections: list[DetectedSymbol] = field(default_factory=list)
    text_regions: list[TextRegion] = field(default_factory=list)
    matched_count: int = 0
    ambiguous_count: int = 0
    unmatched_count: int = 0
    detector_model: str = ""


@dataclass
class GraphContext:
    """Full context retrieved from the knowledge graph for a set of assets."""
    assets: list[AssetInfo] = field(default_factory=list)
    faults: list[FaultEvent] = field(default_factory=list)
    procedures: list[ProcedureInfo] = field(default_factory=list)
    rules: list[RegulatoryRuleInfo] = field(default_factory=list)
    highlights: list[HighlightCoordinates] = field(default_factory=list)
    # document_id + page_number pointers to fetch actual text from Postgres
    pointed_references: list[dict] = field(default_factory=list)


@dataclass
class QueryEntities:
    """Extracted entities and intents from the user query."""
    asset_tags: list[str]
    intents: list[Intent]
    has_safety_keywords: bool


@dataclass
class Citation:
    """A single citation linking a claim to a source."""
    source_file: str
    page_number: int
    claim: str
    chunk_id: str | None = None
    document_id: str | None = None


@dataclass
class FlaggedClaim:
    """A citation that failed verification."""
    claim: str
    cited_source: str
    cited_page: int | None
    reason: str  # e.g. "source_not_in_context", "low_similarity"


@dataclass
class GeneratedAnswer:
    """Raw LLM output before verification."""
    answer_text: str
    citations: list[Citation]


@dataclass
class VerifiedAnswer:
    """LLM output after citation verification."""
    answer_text: str
    verified_citations: list[Citation]
    flagged_claims: list[FlaggedClaim]
    confidence_score: float


# ── API Models (Pydantic) ────────────────────────────────────────

class QueryRequest(BaseModel):
    workspace_id: UUID
    query: str
    session_id: UUID | None = None


class CitationResponse(BaseModel):
    source_file: str | None
    page_number: int | None
    claim: str


class HighlightResponse(BaseModel):
    document_id: str
    asset_tag: str
    bbox_x: float
    bbox_y: float
    bbox_width: float
    bbox_height: float
    page_number: int | None = None
    image_width: int | None = None
    image_height: int | None = None
    image_url: str | None = None
    symbol_class: str | None = None
    confidence: float | None = None
    detector_model: str | None = None
    association_score: float | None = None


class FlaggedClaimResponse(BaseModel):
    claim: str
    cited_source: str
    cited_page: int | None
    reason: str


class QueryResponse(BaseModel):
    answer: str
    citations: list[CitationResponse]
    highlights: list[HighlightResponse]
    flagged_claims: list[FlaggedClaimResponse]
    confidence: float
    asset_tags: list[str]
    intents: list[str]
    session_id: str | None = None
    pid_image_url: str | None = None  # Fallback P&ID image when no highlights


class IngestPDFRequest(BaseModel):
    workspace_id: UUID
    document_type: DocumentType


class IngestCSVRequest(BaseModel):
    workspace_id: UUID


class WorkspaceCreateRequest(BaseModel):
    name: str
    industry_type: str | None = None
