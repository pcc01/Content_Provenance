"""
Data models for the AI Translation Provenance System.
Implements W3C PROV-DM concepts: Entity, Activity, Agent, and their relations.
"""

import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field

# ─── Enumerations ─────────────────────────────────────────────────────────────

class TranslationMethod(str, Enum):
    AI = "ai"
    HUMAN = "human"
    HYBRID = "hybrid"          # AI draft + human post-edit


class DeploymentContext(str, Enum):
    WEBSITE = "website"
    BANNER_AD = "banner_ad"
    MARKETING_CAMPAIGN = "marketing_campaign"
    EMAIL = "email"
    MOBILE_APP = "mobile_app"
    SOCIAL_MEDIA = "social_media"
    PRINT = "print"
    API = "api"
    # A CMS integration push (app/core/cms_service.py) — distinct from the
    # generic API context above so a deployment's provenance trail makes
    # clear it landed via the CMS integration, not an arbitrary API caller.
    CMS = "cms"
    # A GitHub integration push (app/core/github_service.py) — a pull
    # request opened against a dev team's own repo, distinct from CMS above.
    GITHUB = "github"
    OTHER = "other"


class TranslationStatus(str, Enum):
    PENDING = "pending"
    IN_PROGRESS = "in_progress"
    COMPLETED = "completed"
    REVIEWED = "reviewed"
    PUBLISHED = "published"
    DEPRECATED = "deprecated"


class ProvenanceRelation(str, Enum):
    WAS_GENERATED_BY = "wasGeneratedBy"      # W3C PROV
    WAS_DERIVED_FROM = "wasDerivedFrom"      # W3C PROV
    WAS_ATTRIBUTED_TO = "wasAttributedTo"    # W3C PROV
    USED = "used"                            # W3C PROV
    WAS_ASSOCIATED_WITH = "wasAssociatedWith"# W3C PROV
    WAS_INFORMED_BY = "wasInformedBy"        # W3C PROV
    WAS_REVISION_OF = "wasRevisionOf"        # W3C PROV — links successive versions of a translation


class IngestDirection(str, Enum):
    IN = "in"
    OUT = "out"


class RedriveRunStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class RedriveOutcome(str, Enum):
    REDRIVEN = "redriven"
    SKIPPED_ABOVE_THRESHOLD = "skipped_above_threshold"
    FAILED = "failed"
    NO_BUDGET = "no_budget"
    PENDING_APPROVAL = "pending_approval"  # human-in-the-loop: redriven text proposed, not yet applied
    REJECTED = "rejected"                  # a human reviewer declined the proposed redrive
    SENT_TO_TMS = "sent_to_tms"            # routed to a TMS (Crowdin) for human review — resolved by its webhook


class QualityReportStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class QualityReportBucket(str, Enum):
    """Which lane a unit lands in after evaluation — the stop-point between
    "evaluate" and "redrive". Drives the default recommended_action and the
    Phase 3 per-bucket routing table."""
    PASS = "pass"                    # at/above threshold, no critical error
    BELOW_QUALITY = "below_quality"  # numeric score under the quality threshold
    HARD_FAIL = "hard_fail"          # a critical MQM error regardless of the number
    BELOW_STYLE = "below_style"      # style-adherence score under style_threshold
    NEEDS_REVIEW = "needs_review"    # evaluator couldn't render a verdict (score is None)


class RecommendedAction(str, Enum):
    NONE = "none"    # PASS — leave the unit alone
    HUMAN = "human"  # route to a human reviewer (PENDING_APPROVAL)
    MT = "mt"        # retranslate with a machine engine


class SiteAuditStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"


class SiteAuditCheck(str, Enum):
    """The pluggable checks a SiteAudit run can enable — see
    app/core/audit/checks/. New checks just need a new value here plus a
    matching module; SiteAuditFinding.detail's free-form JSON means no
    schema change is needed for new finding shapes within a check."""
    MIXED_LOCALE = "mixed_locale"
    RTL_READINESS = "rtl_readiness"
    ICU_I18N = "icu_i18n"
    PRIVACY = "privacy"
    TEXT_EXPANSION = "text_expansion"
    FONT_COVERAGE = "font_coverage"
    HREFLANG = "hreflang"
    COOKIE_CONSENT = "cookie_consent"
    PLACEHOLDER_LEAK = "placeholder_leak"
    LOCALE_FORMAT = "locale_format"
    TRANSLATION_COVERAGE = "translation_coverage"
    LOCALE_SWITCHER = "locale_switcher"
    SEO_METADATA = "seo_metadata"
    PAYMENT_LOCALIZATION = "payment_localization"


class SiteAuditSeverity(str, Enum):
    INFO = "info"
    WARNING = "warning"
    CRITICAL = "critical"


class ImageAssetKind(str, Enum):
    CONTEXT = "context"            # a reference screenshot shown alongside a text segment for reviewer context
    TRANSLATABLE = "translatable"  # a source or target image asset with its own provenance chain (e.g. a banner)


class DocumentFormat(str, Enum):
    TEXT = "text"
    MARKDOWN = "markdown"
    # Phase 18 — one TranslationUnit per row (see app/api/documents.py's
    # _parse_csv_blocks), not one per blank-line-delimited block like
    # TEXT/MARKDOWN — a CSV export's rows are already the natural segment
    # boundary, e.g. a CMS's "string key, English text" export.
    CSV = "csv"
    # Phase 7 — slide deck. One TranslationUnit per text-bearing shape (or
    # speaker-note paragraph), each with a DocumentShape holding its slide
    # index + fractional bounding box, for the layout-aware deck review.
    PPTX = "pptx"
    # Phase 7 — PDF: one unit per text block, DocumentShape carries page
    # index + fractional bbox (PyMuPDF), reviewed like a deck.
    PDF = "pdf"
    # Phase 7 — DOCX: flow document, one unit per paragraph / table cell,
    # DocumentShape has no geometry — reviewed as a bilingual reader.
    DOCX = "docx"


class DocumentShapeKind(str, Enum):
    TITLE = "title"
    BODY = "body"
    CAPTION = "caption"
    TABLE_CELL = "table_cell"
    SPEAKER_NOTE = "speaker_note"
    CHART_LABEL = "chart_label"
    OTHER = "other"


class StyleRuleType(str, Enum):
    """See docs/graphrag-provenance-proposal.md §5 — the axes
    StyleAdherenceScorer judges a translation against."""
    TONE = "tone"
    VOICE = "voice"
    TERMINOLOGY = "terminology"
    FORMATTING = "formatting"


class StyleRuleSeverity(str, Enum):
    MINOR = "minor"
    MAJOR = "major"
    CRITICAL = "critical"


class ExemplarOrigin(str, Enum):
    """Where a TranslationExemplar came from — origin_agent_id (via
    ProvenanceAgent.organization) carries the vendor's identity when
    origin=VENDOR, letting Phase 14's vendor scorecard aggregate by it."""
    VENDOR = "vendor"
    AI = "ai"
    HUMAN = "human"


# ─── W3C PROV-DM Core Concepts ───────────────────────────────────────────────

class ProvenanceAgent(BaseModel):
    """W3C PROV Agent - a person, software agent, or organization."""
    id: str = Field(default_factory=lambda: f"agent:{uuid.uuid4()}")
    name: str
    agent_type: str  # "SoftwareAgent" | "Person" | "Organization"
    model_version: Optional[str] = None          # e.g. "claude-3-7-sonnet"
    organization: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ProvenanceActivity(BaseModel):
    """W3C PROV Activity - something that occurred over a period of time."""
    id: str = Field(default_factory=lambda: f"activity:{uuid.uuid4()}")
    activity_type: str                           # "Translation" | "Review" | "Publication"
    started_at: datetime
    ended_at: Optional[datetime] = None
    agent_id: str                                # who/what performed the activity
    used_entity_ids: List[str] = Field(default_factory=list)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ProvenanceEntity(BaseModel):
    """W3C PROV Entity - a physical, digital, conceptual, or other kind of thing."""
    id: str = Field(default_factory=lambda: f"entity:{uuid.uuid4()}")
    entity_type: str                             # "SourceText" | "Translation" | "DeployedContent"
    was_generated_by: Optional[str] = None       # activity ID
    was_derived_from: Optional[str] = None       # parent entity ID
    was_attributed_to: Optional[str] = None      # agent ID
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    invalidated_at: Optional[datetime] = None
    attributes: Dict[str, Any] = Field(default_factory=dict)


# ─── Translation Models ───────────────────────────────────────────────────────

class SourceContent(BaseModel):
    """The original content to be translated."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    content: str
    language: str                                # BCP-47 language tag e.g. "en-US"
    content_type: str = "text/plain"             # MIME type
    domain: Optional[str] = None                 # subject domain e.g. "legal", "marketing"
    author: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class TranslationUnit(BaseModel):
    """
    XLIFF-aligned translation unit.
    Maps to <unit> in XLIFF 2.0.
    """
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    source_id: str
    source_text: str
    source_language: str
    target_text: Optional[str] = None
    target_language: str
    
    # Provenance
    translation_method: TranslationMethod
    translated_by_agent_id: str
    translated_at: Optional[datetime] = None
    reviewed_by_agent_id: Optional[str] = None
    reviewed_at: Optional[datetime] = None
    
    # Quality
    confidence_score: Optional[float] = Field(None, ge=0.0, le=1.0)
    quality_score: Optional[float] = Field(None, ge=0.0, le=100.0)  # MQM scale
    
    status: TranslationStatus = TranslationStatus.PENDING
    
    # W3C PROV entity ID for this unit
    prov_entity_id: Optional[str] = None
    
    metadata: Dict[str, Any] = Field(default_factory=dict)


class TranslationUnitVersion(BaseModel):
    """Full edit history for a TranslationUnit's target_text — one row per
    version. source_event distinguishes how the version came to be, which
    matters for provenance (an "import" or "redrive" version is attributed
    differently than a plain "human_edit")."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    unit_id: str
    version_number: int
    target_text: str
    translated_by_agent_id: str
    method: TranslationMethod
    created_at: datetime = Field(default_factory=datetime.utcnow)
    source_event: str = "initial"  # initial | human_edit | import | redrive
    quality_score: Optional[float] = None
    note: Optional[str] = None


class ScoreErrorSeverity(str, Enum):
    """MQM's four severity levels (themqm.org/guidance/values-and-scores/),
    with their standard penalty multipliers noted for reference —
    NEUTRAL=0, MINOR=1, MAJOR=5, CRITICAL=25 in MQM's own worked example.
    This codebase's ClaudeQualityScorer uses its own multipliers
    (25/10/3 for critical/major/minor — see claude_scorer.py's docstring
    for why those weren't changed to MQM's literal defaults) but reuses
    MQM's four-level vocabulary, including NEUTRAL, added in Phase 15."""
    NEUTRAL = "neutral"
    MINOR = "minor"
    MAJOR = "major"
    CRITICAL = "critical"


class ScoreError(BaseModel):
    severity: ScoreErrorSeverity
    count: int = 1
    # Phase 15 — the MQM-Core mnemonic Error Type ID this error belongs to
    # (see app/core/scoring/mqm_types.py), e.g. "mistranslation",
    # "term-inconsistency". Optional/free-form string rather than importing
    # the MQMErrorType enum here — this model shouldn't need to know the
    # scoring layer's taxonomy module exists, only store whatever string it
    # returns (same "free-form, no schema coupling" choice already made for
    # SiteAuditFinding.detail and RedriveRunItem.detail elsewhere in this
    # file). None means the scorer didn't (or couldn't) classify a type,
    # matching pre-Phase-15 behavior exactly.
    error_type: Optional[str] = None


class QualityScore(BaseModel):
    """One quality assessment of a unit's CURRENT version (see
    TranslationUnitVersion). score is 0-100, lower = worse — the same
    convention peripateticware's QE scorer uses. score=None means the
    evaluator couldn't render a verdict (needs_review=True)."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    unit_id: str
    version_id: Optional[str] = None
    score: Optional[float] = Field(None, ge=0.0, le=100.0)
    scorer: str  # "deterministic" | "claude" | "ollama"
    reasons: List[str] = Field(default_factory=list)
    errors: List[ScoreError] = Field(default_factory=list)
    raw_response: Optional[str] = None
    needs_review: bool = False
    # Phase 15 — MQM's "any critical error ⇒ automatic Fail" rule
    # (themqm.org/guidance/values-and-scores/), decoupled from the numeric
    # score: a unit with one critical error and nothing else might still
    # score 75/100 under the additive penalty formula, which reads as
    # "mostly fine" — hard_fail=True flags it regardless of where the
    # number lands. See RedriveEngine, which treats this as an additional,
    # independent redrive trigger alongside the numeric threshold.
    hard_fail: bool = False
    scored_at: datetime = Field(default_factory=datetime.utcnow)


class RedriveRunItem(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    run_id: str
    unit_id: str
    before_score: Optional[float] = None
    after_score: Optional[float] = None
    outcome: RedriveOutcome
    detail: Optional[str] = None
    # Human-in-the-loop (only populated when the run's require_human_approval
    # is set and this item's outcome is/was PENDING_APPROVAL): the candidate
    # text a human must approve before it becomes the unit's live translation.
    proposed_text: Optional[str] = None
    approved_by: Optional[str] = None
    approved_at: Optional[datetime] = None


class RoutingTarget(BaseModel):
    """One routing decision: what to do with a unit, and (for mt/human) which
    translation engine drafts it. provider/model None = fall back to the
    run's default engine."""
    action: RecommendedAction
    provider: Optional[str] = None  # a translation-backend provider name
    model: Optional[str] = None
    # For action=human: where the review happens. None / "in_app" = the
    # built-in PENDING_APPROVAL queue; "crowdin" = push to the TMS instead
    # (app/core/tms_service.send_unit_for_review), resolved by its webhook.
    review_venue: Optional[str] = None


class RedriveRouting(BaseModel):
    """How a report-gated redrive routes each unit. Resolution per item,
    later layers win: item.recommended_action -> default -> by_bucket[bucket]
    -> item.route_override (action only) -> by_unit[unit_id]. A layer that
    leaves provider/model None doesn't clear one an earlier layer set, so an
    override can change only the action and inherit the engine."""
    default: Optional[RoutingTarget] = None
    by_bucket: Dict[str, RoutingTarget] = Field(default_factory=dict)  # key = QualityReportBucket value
    by_unit: Dict[str, RoutingTarget] = Field(default_factory=dict)    # key = unit_id


class RedriveRun(BaseModel):
    """A single threshold-quality redrive pass: score everything in scope
    (skipping units already scored against their current version), redrive
    whatever scores below `threshold`.

    require_human_approval: when True, a below-threshold unit's redrive is
    generated but NOT applied — the item sits as PENDING_APPROVAL with its
    proposed_text until a human calls the approve/reject endpoint. Some
    organizations require a human in the loop before AI-driven changes go
    live even when the automated score/threshold decision itself is trusted;
    this makes that an opt-in step rather than the only mode."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    status: RedriveRunStatus = RedriveRunStatus.PENDING
    threshold: float
    # Phase 13 — a second, independent threshold axis: a unit redrives if
    # EITHER its quality score falls below `threshold` OR its style
    # adherence score falls below `style_threshold`. None (the default)
    # means style is scored and recorded (when a style guide is in scope)
    # but never itself triggers a redrive — opt-in, since not every
    # deployment has style guides configured yet.
    style_threshold: Optional[float] = None
    # style_guide_id to score against — falls back to scope["style_guide_id"]
    # if not set explicitly; None scores against no particular guide (§5's
    # ClaudeStyleScorer still judges general tone/voice consistency).
    style_guide_id: Optional[str] = None
    scope: Dict[str, Any] = Field(default_factory=dict)  # e.g. {"target_language": "fr-FR"} or {"unit_ids": [...]}
    scoring_provider: str
    redrive_provider: str
    require_human_approval: bool = False
    triggered_by: Optional[str] = None
    # Phase 3 (report-gated redrive) — set when this run was launched from a
    # saved QualityReport instead of re-scoring a scope. `routing` is the
    # RedriveRouting used, kept for provenance and re-runs; per-item routing
    # (mt vs human, and which engine) is recorded in each item's detail.
    from_report_id: Optional[str] = None
    routing: Optional[Dict[str, Any]] = None
    # Phase 4 — report-gated runs only. Off: an mt redrive whose candidate
    # clears the report's threshold on a second-pass score is applied
    # immediately; a candidate that doesn't clear it is held as
    # PENDING_APPROVAL instead of going live. On: every mt candidate is held
    # for a human sign-off regardless of its second-pass score.
    second_review: bool = False
    started_at: datetime = Field(default_factory=datetime.utcnow)
    finished_at: Optional[datetime] = None
    summary: Dict[str, Any] = Field(default_factory=dict)
    items: List[RedriveRunItem] = Field(default_factory=list)


class QualityReportItem(BaseModel):
    """One unit's row in a QualityReport — a frozen snapshot of its
    evaluation, plus the bucket/action that snapshot implies. `quality_score_id`
    points at the QualityScore row the evaluate pass persisted (scoring is
    still free and side-effect-safe to repeat), so the report never has to
    re-derive the number. `route_override` is None until a reviewer changes
    the routing in Phase 3's console."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    report_id: str
    unit_id: str
    quality_score_id: Optional[str] = None
    scorer: str  # "deterministic" | provider name — who produced before_score
    before_score: Optional[float] = None
    style_score: Optional[float] = None
    reasons: List[str] = Field(default_factory=list)
    errors: List[ScoreError] = Field(default_factory=list)
    hard_fail: bool = False
    needs_review: bool = False
    bucket: QualityReportBucket
    recommended_action: RecommendedAction
    route_override: Optional[RecommendedAction] = None
    # False = the score leaned on a research/non-commercial-only signal
    # (M-Prometheus, XCOMET, CometKiwi). None = operator must assert (an
    # unclassified local checkpoint). See app/core/scoring/licensing.py.
    commercial_safe: Optional[bool] = None
    source_text_len: int = 0
    # Phase 6 — XCOMET localized error spans, attached after the fact via
    # POST /quality/reports/{id}/attach-xcomet (optional, non-commercial).
    # Each: {text, severity: minor|major|critical, start, end} — offsets
    # into the unit's target_text, or None when they can't be recovered.
    error_spans: List[Dict[str, Any]] = Field(default_factory=list)


class QualityReport(BaseModel):
    """The artifact the "produce a report" step emits — a persisted,
    exportable snapshot of one evaluate pass over a scope, with per-unit
    buckets and a default routing recommendation. It spends no translation
    budget; Phase 3's redrive consumes it instead of re-scoring."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    status: QualityReportStatus = QualityReportStatus.PENDING
    scope: Dict[str, Any] = Field(default_factory=dict)
    quality_threshold: float
    style_threshold: Optional[float] = None
    style_guide_id: Optional[str] = None
    scoring_provider: str
    scoring_model: Optional[str] = None
    reference_mode: Optional[str] = None  # mprometheus only
    triggered_by: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    finished_at: Optional[datetime] = None
    # counts keyed by QualityReportBucket value
    summary: Dict[str, Any] = Field(default_factory=dict)
    # units, below_threshold, hard_fail, needs_review, est_source_chars,
    # commercial_safe / non_commercial / commercial_unknown split
    totals: Dict[str, Any] = Field(default_factory=dict)
    items: List[QualityReportItem] = Field(default_factory=list)


class ReviewNote(BaseModel):
    """A reviewer comment — either on one translation unit (the notes
    thread in the review UI's segment drawer) or, for Phase 10's live
    review workflow, on a whole page (`page_url`+`target_language`) for
    observations that don't map to a single segment ("use formal register
    throughout this page"). Exactly one of `unit_id` or
    (`page_url`+`target_language`) is set, never both — same polymorphic-id
    pattern already used for `provenance_bundles.translation_unit_id`.
    parent_id makes a flat list threadable without a recursive tree
    structure."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    unit_id: Optional[str] = None
    page_url: Optional[str] = None
    target_language: Optional[str] = None
    author: str
    body: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    resolved: bool = False
    parent_id: Optional[str] = None


class IngestEvent(BaseModel):
    """One row per XLIFF document entering (import) or leaving (export) the
    system — the literal 'track everything entering and leaving' ledger."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    direction: IngestDirection
    format: str = "xliff"
    source_system: Optional[str] = None
    xliff_document_id: Optional[str] = None
    unit_count: int = 0
    created_at: datetime = Field(default_factory=datetime.utcnow)


class DeploymentRecord(BaseModel):
    """Tracks where translated content is deployed/used."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    translation_unit_id: str
    context: DeploymentContext
    location: str                               # URL, campaign name, ad ID, etc.
    deployed_at: datetime = Field(default_factory=datetime.utcnow)
    deployed_by: Optional[str] = None
    version: Optional[str] = None
    is_active: bool = True
    retired_at: Optional[datetime] = None
    prov_entity_id: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class TranslationProject(BaseModel):
    """Groups related translations into a project."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    description: Optional[str] = None
    source_language: str
    target_languages: List[str]
    context: DeploymentContext
    created_at: datetime = Field(default_factory=datetime.utcnow)
    created_by: Optional[str] = None
    translation_units: List[str] = Field(default_factory=list)  # IDs
    metadata: Dict[str, Any] = Field(default_factory=dict)


# ─── Image Assets ──────────────────────────────────────────────────────────

class ImageAsset(BaseModel):
    """An uploaded image file — either a `context` screenshot shown next to
    a text segment for reviewer context, or a `translatable` image (source
    or target) that carries its own provenance chain (e.g. a localized
    banner)."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    kind: ImageAssetKind
    storage_path: str            # relative path under settings.image_storage_dir
    content_type: str
    checksum: str                # sha256 of the file contents
    original_filename: Optional[str] = None
    alt_text: Optional[str] = None
    uploaded_at: datetime = Field(default_factory=datetime.utcnow)
    uploaded_by: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ImageTranslationUnit(BaseModel):
    """The image-asset analogue of TranslationUnit — 'this source image,
    localized into this target language.' target_image_id is None until a
    localized image is attached (a human/tool upload, or a future
    image-generation backend). overlay_text_unit_ids optionally links to
    ordinary TranslationUnits for text embedded IN the image (e.g. a
    banner's headline), so that text gets the full text-provenance/scoring/
    redrive treatment while still being understood as part of this image."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    source_image_id: str
    target_image_id: Optional[str] = None
    source_language: str
    target_language: str

    translation_method: TranslationMethod
    translated_by_agent_id: str
    translated_at: Optional[datetime] = None
    reviewed_by_agent_id: Optional[str] = None
    reviewed_at: Optional[datetime] = None

    confidence_score: Optional[float] = Field(None, ge=0.0, le=1.0)
    quality_score: Optional[float] = Field(None, ge=0.0, le=100.0)
    status: TranslationStatus = TranslationStatus.PENDING

    overlay_text_unit_ids: List[str] = Field(default_factory=list)
    prov_entity_id: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class ImageContextLink(BaseModel):
    """Attaches a `context`-kind ImageAsset to a TranslationUnit — 'this
    screenshot shows this text segment in context,' for the review UI."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    image_id: str
    translation_unit_id: str
    note: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


# ─── Documents (Phase 7a: plain text / Markdown in-context review) ─────────

class Document(BaseModel):
    """A plain-text or Markdown file imported for in-context review. Its
    content lives as ordinary TranslationUnits (one per paragraph/block),
    each tagged in `metadata` with {"document_id": ..., "position": N} —
    reusing TranslationUnit's existing free-form metadata field rather than
    a join table, since ordering is the only extra structure a document
    needs. The Review Shell's DocumentViewer page fetches those units back
    in order and renders them as the "target page" the overlay SDK tags,
    the same way any other in-context-reviewed page works."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    title: str
    original_filename: Optional[str] = None
    format: DocumentFormat
    source_language: str
    created_at: datetime = Field(default_factory=datetime.utcnow)
    uploaded_by: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class DocumentShape(BaseModel):
    """Phase 7 — one text-bearing shape (or speaker-note paragraph) on a
    slide, with its geometry, so the deck review can reconstruct the slide
    layout and draw score-coloured boxes over it (the same rect-based
    overlay the inline review already uses). Bounding box is stored as
    fractions of the slide (0-1), layout-independent. `unit_id` links to
    the TranslationUnit that carries the actual source/target text; a
    speaker note or an empty decorative shape may have none."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    document_id: str
    page_index: int                 # 0-based slide number
    page_width: float               # slide EMU width, for aspect ratio
    page_height: float
    shape_index: int                # z-order within the slide
    reading_order: int              # visual top-to-bottom, left-to-right rank
    kind: DocumentShapeKind = DocumentShapeKind.OTHER
    x: Optional[float] = None       # bbox as slide fractions; None for speaker notes
    y: Optional[float] = None
    w: Optional[float] = None
    h: Optional[float] = None
    unit_id: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)


# ─── Page Snapshots (Phase 8: non-cooperative page review) ─────────────────

class PageSnapshot(BaseModel):
    """A fetched-and-rewritten copy of an arbitrary URL — the "template" for
    Phase 8's fetch+rewrite loader, and the structural anchor Phase 9's
    time-travel reconstruction reads from. `html` is the fully rewritten
    document (data-tu-id tags, target-locale text baked in at fetch time,
    absolute asset URLs, the review-sdk script injected) — re-fetching
    creates a NEW row rather than overwriting, so the history of what a
    page's structure looked like over time is preserved the same way
    TranslationUnitVersion preserves segment-level history."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    url: str
    target_language: str
    html: str
    harvested_unit_ids: List[str] = Field(default_factory=list)
    fetched_at: datetime = Field(default_factory=datetime.utcnow)


class SiteAudit(BaseModel):
    """Phase 11 — a crawl of a THIRD-PARTY site (not this system's own
    translation units) looking for i18n/l10n/compliance issues: mixed
    locales, RTL/logical-CSS readiness, ICU/i18n-tooling usage, and privacy-
    policy language mismatches. Mirrors RedriveRun's parent-run shape, one
    level deeper (SiteAuditPage) for the crawled-page inventory."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    root_url: str
    primary_language: str
    max_pages: int = 40
    checks: List[SiteAuditCheck] = Field(default_factory=lambda: list(SiteAuditCheck))
    status: SiteAuditStatus = SiteAuditStatus.PENDING
    # The requester's email — required at the API layer (see AuditRunRequest
    # in app/api/audit.py) once this tool is public-facing: every report is
    # a lead. Optional here (not at the API boundary) so existing/internal
    # rows and any future non-lead-gen caller aren't forced to have one.
    requester_email: Optional[str] = None
    triggered_by: Optional[str] = None
    started_at: datetime = Field(default_factory=datetime.utcnow)
    finished_at: Optional[datetime] = None
    pages_crawled: int = 0
    error: Optional[str] = None
    # True when `error` is specifically "the target site blocked automated
    # crawling" (robots.txt disallow, bot-detection/CAPTCHA interstitial —
    # see runner.py) rather than a bad URL or network failure. The public
    # landing page uses this to show a consultative "we'll follow up
    # personally" message instead of a flat error for a visitor curious
    # enough to submit their site — a real, actionable UX distinction the
    # error STRING alone shouldn't be pattern-matched for.
    blocked: bool = False


class SiteAuditPage(BaseModel):
    """One crawled page within a SiteAudit run."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    audit_id: str
    url: str
    html_lang_attr: Optional[str] = None
    expected_locale: Optional[str] = None
    detected_language: Optional[str] = None
    status_code: Optional[int] = None
    fetched_at: datetime = Field(default_factory=datetime.utcnow)


class SiteAuditFinding(BaseModel):
    """One issue surfaced by a check. `finding_type` and `detail` are
    deliberately free-form (a string + a JSON blob) rather than one column
    per possible shape — new finding types across all four checks need no
    schema change, same flexibility RedriveRunItem.detail/
    ProvenanceEntity.attributes already rely on elsewhere. `page_id` is
    nullable because some findings span two pages (e.g. a privacy policy's
    language not matching the page that links to it) — the secondary URL
    lives in `detail`, not a second FK column."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    audit_id: str
    page_id: Optional[str] = None
    check: SiteAuditCheck
    finding_type: str
    severity: SiteAuditSeverity = SiteAuditSeverity.WARNING
    summary: str
    detail: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.utcnow)


# ─── Full Provenance Record ───────────────────────────────────────────────────

class ProvenanceRecord(BaseModel):
    """
    Complete W3C PROV-DM provenance bundle for a translation unit.
    Serializable to PROV-N, PROV-JSON, or PROV-XML.
    Cross-references the XLIFF 2.0 document that embeds this provenance.
    """
    bundle_id: str = Field(default_factory=lambda: f"bundle:{uuid.uuid4()}")
    translation_unit_id: str
    # Cross-reference: the XLIFF document that carries embedded provenance
    xliff_document_id: Optional[str] = None
    generated_at: datetime = Field(default_factory=datetime.utcnow)
    
    # W3C PROV core elements
    entities: List[ProvenanceEntity] = Field(default_factory=list)
    activities: List[ProvenanceActivity] = Field(default_factory=list)
    agents: List[ProvenanceAgent] = Field(default_factory=list)
    
    # Relations (W3C PROV)
    relations: List[Dict[str, str]] = Field(default_factory=list)
    
    # Human-readable summary
    summary: Optional[str] = None


# ─── Phase 13: pgGraph + tone/style/voice provenance ────────────────────────
# See docs/graphrag-provenance-proposal.md for the evaluation and
# ROADMAP.md's Phase 13 entry for the build plan. Embeddings are an
# internal retrieval-layer detail (app/core/graph/embeddings.py,
# app/core/db/repository.py) — deliberately not modeled here, so API
# responses built from these Pydantic models never leak a 384-float vector.

class StyleGuide(BaseModel):
    """A versioned brand voice/style reference. supersedes_id chains to the
    guide this one replaces — see StyleGuideRow's docstring for why the
    chain is a plain nullable id rather than an FK."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    name: str
    version: str = "1.0"
    locale: Optional[str] = None  # None = applies to all locales
    voice_description: Optional[str] = None
    tone_attributes: Dict[str, Any] = Field(default_factory=dict)
    supersedes_id: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    created_by: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)


class StyleGuideRule(BaseModel):
    """A single structured, retrievable fact — not a prose chunk. See §7 of
    the proposal doc (Barry et al. 2025's FactRAG lesson: retrieve facts
    like this, not raw style-guide passages)."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    style_guide_id: str
    rule_type: StyleRuleType
    rule_text: str
    severity: StyleRuleSeverity = StyleRuleSeverity.MINOR
    applies_to_locale: Optional[str] = None
    source_term: Optional[str] = None
    target_term: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class GlossaryTerm(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    style_guide_id: Optional[str] = None
    source_term: str
    target_term: Optional[str] = None
    locale: Optional[str] = None
    do_not_translate: bool = False
    notes: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class TranslationExemplar(BaseModel):
    """A known-good source/target pair used as retrieval context — see
    TranslationExemplarRow's docstring."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    source_text: str
    target_text: str
    source_language: str
    target_language: str
    origin: ExemplarOrigin = ExemplarOrigin.VENDOR
    origin_agent_id: Optional[str] = None
    style_guide_id: Optional[str] = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = Field(default_factory=dict)


class GraphNode(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    node_type: str
    ref_table: str
    ref_id: str
    label: Optional[str] = None
    properties: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class GraphEdge(BaseModel):
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    src_node_id: str
    dst_node_id: str
    edge_type: str
    properties: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.utcnow)


class StyleAdherenceScore(BaseModel):
    """The tone/voice/style analogue of QualityScore — same 0-100,
    lower-is-worse convention (see QualityScore's docstring), scored
    against a specific StyleGuide."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    unit_id: str
    style_guide_id: Optional[str] = None
    tone_score: Optional[float] = Field(None, ge=0.0, le=100.0)
    voice_score: Optional[float] = Field(None, ge=0.0, le=100.0)
    terminology_score: Optional[float] = Field(None, ge=0.0, le=100.0)
    overall_score: Optional[float] = Field(None, ge=0.0, le=100.0)
    scorer: str
    reasons: List[str] = Field(default_factory=list)
    raw_response: Optional[str] = None
    needs_review: bool = False
    scored_at: datetime = Field(default_factory=datetime.utcnow)


class ConsistencyFinding(BaseModel):
    """Phase 14 — one issue surfaced by app/core/consistency/checker.py.
    finding_type: "term_drift" (a term's associated units don't match its
    expected rendering — none of them do, a systemic gap) |
    "term_inconsistency" (SOME units match, some don't — the same term
    rendered two different ways) | "tone_spread" (tone scores vary widely
    across units sharing a style rule). Deliberately free-form `detail`
    (JSON blob), same flexibility SiteAuditFinding.detail already relies
    on — new finding shapes need no schema change."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    finding_type: str
    severity: str = "warning"  # info | warning
    summary: str
    unit_ids: List[str] = Field(default_factory=list)
    detail: Dict[str, Any] = Field(default_factory=dict)


class ConsistencyCheckResult(BaseModel):
    """Read-only, computed-on-demand — not persisted as its own run table
    (unlike SiteAudit/RedriveRun). Clusters units by shared GlossaryTerm/
    StyleGuideRule graph_edges and compares only within each cluster — the
    O(k·n) technique from Barry et al. 2025, §7 of
    docs/graphrag-provenance-proposal.md — rather than an O(n²) full
    pairwise scan across `scope`."""
    scope: Dict[str, Any] = Field(default_factory=dict)
    units_checked: int = 0
    findings: List[ConsistencyFinding] = Field(default_factory=list)
    checked_at: datetime = Field(default_factory=datetime.utcnow)


class VendorScorecardEntry(BaseModel):
    """Phase 14 — one row of the vendor/agent scorecard: average quality
    and style-adherence scores for every TranslationUnit whose
    translated_by_agent_id belongs to this organization. Covers vendor
    agents (XLIFF import's `external:{source_system}`, TMX import's
    `vendor:{source_system}`) and AI agents (e.g. "Anthropic") alike —
    the point is comparing them on equal footing, not just vendors against
    each other. See docs/graphrag-provenance-proposal.md §9b.2."""
    organization: str
    unit_count: int
    avg_quality_score: Optional[float] = None
    avg_style_score: Optional[float] = None
    avg_tone_score: Optional[float] = None
    avg_voice_score: Optional[float] = None
    avg_terminology_score: Optional[float] = None


class AutomaticMetricScore(BaseModel):
    """Phase 15 — see AutomaticMetricScoreRow's docstring
    (app/core/db/models.py) for why this is a third, independent axis
    rather than a column on QualityScore or StyleAdherenceScore."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    unit_id: str
    metric: str  # "meteor" | "comet_kiwi" | "xcomet"
    score: Optional[float] = Field(None, ge=0.0, le=100.0)
    raw_score: Optional[float] = None
    reference_type: Optional[str] = None
    reference_unit_version_id: Optional[str] = None
    detail: Dict[str, Any] = Field(default_factory=dict)
    scored_at: datetime = Field(default_factory=datetime.utcnow)


class RetrievedFact(BaseModel):
    """One structured fact returned by the hybrid vector+graph retrieval
    layer (app/core/graph/retrieval.py) — what actually gets shown to the
    LLM and recorded on the ContextRetrieval PROV activity, never a raw
    prose chunk. kind is "rule" | "term" | "exemplar"."""
    kind: str
    id: str
    text: str  # compact, human/LLM-readable rendering of the fact
    source: str = "graph"  # "vector" | "graph" — how it was found, for provenance detail


class StyleContextRetrieval(BaseModel):
    """Everything retrieve_style_context() found for one source text —
    passed to the translation backend as prompt context and to
    prov_builder.py to record the ContextRetrieval activity."""
    rules: List[RetrievedFact] = Field(default_factory=list)
    terms: List[RetrievedFact] = Field(default_factory=list)
    exemplars: List[RetrievedFact] = Field(default_factory=list)
    style_guide_id: Optional[str] = None

    @property
    def is_empty(self) -> bool:
        return not (self.rules or self.terms or self.exemplars)

    def as_prompt_context(self) -> str:
        """Compact, LLM-facing rendering — small structured facts, not raw
        passages (the FactRAG token-efficiency lesson, §7 of the proposal
        doc)."""
        lines: List[str] = []
        if self.rules:
            lines.append("Style/voice/tone rules to follow:")
            lines.extend(f"- {r.text}" for r in self.rules)
        if self.terms:
            lines.append("Glossary terms to use:")
            lines.extend(f"- {t.text}" for t in self.terms)
        if self.exemplars:
            lines.append("Prior approved translations for reference:")
            lines.extend(f"- {e.text}" for e in self.exemplars)
        return "\n".join(lines)


# ─── API Request/Response Schemas ─────────────────────────────────────────────

class TranslateRequest(BaseModel):
    source_text: str = Field(..., min_length=1, max_length=50000)
    source_language: str = Field(..., example="en-US")
    target_language: str = Field(..., example="fr-FR")
    method: TranslationMethod = TranslationMethod.AI
    context: DeploymentContext = DeploymentContext.WEBSITE
    deployment_location: Optional[str] = Field(None, example="https://example.com/about")
    project_id: Optional[str] = None
    domain: Optional[str] = Field(None, example="marketing")
    translator_name: Optional[str] = None       # for human translations
    # Phase 13 — restricts retrieval to one style guide; None lets
    # retrieval consider every guide (filtered by locale/similarity only).
    style_guide_id: Optional[str] = None
    # Phase 16 — overrides settings.translation_provider for this request
    # only: "mock" | "anthropic" | "openai" | "gemini" | "deepl" | "google"
    # | "mstranslator" | "ollama" | "lmstudio" | "vllm". None = app default.
    provider: Optional[str] = None
    # Phase 18 — which model to run WITHIN provider, for the three local
    # servers that host more than one (Ollama/LMStudio/vLLM) — discovered
    # live via GET /api/v1/models/{provider}, not a fixed list. Ignored by
    # every other provider (OpenAI/Gemini/Anthropic/DeepL/Google/MS
    # Translator each have exactly one configured model, no picker needed).
    model: Optional[str] = None


class TranslateResponse(BaseModel):
    translation_unit_id: str
    source_text: str
    translated_text: str
    source_language: str
    target_language: str
    method: TranslationMethod
    confidence_score: Optional[float]
    provenance_record_id: str
    xliff_document_id: str
    status: TranslationStatus
    translated_at: datetime


class ProvenanceQueryResponse(BaseModel):
    translation_unit_id: str
    provenance: ProvenanceRecord
    deployment_records: List[DeploymentRecord]
    xliff_reference: str
    prov_json: Dict[str, Any]


class SearchRequest(BaseModel):
    query: str
    source_language: Optional[str] = None
    target_language: Optional[str] = None
    method: Optional[TranslationMethod] = None
    context: Optional[DeploymentContext] = None
    top_k: int = Field(10, ge=1, le=50)


# ─── Translate Workbench (initial-translation tab) ───────────────────────────

class UpdateTargetRequest(BaseModel):
    """Inline edit of a unit's target_text from the review grid — persisted as
    a new `human_edit` version by save_translation_unit's diff check."""
    target_text: str = Field(..., min_length=1, max_length=50000)
    edited_by: Optional[str] = None


class TranslateUnitRequest(BaseModel):
    """(Re)translate an existing unit in place with a chosen engine — the
    workbench's 'from units' source. provider/model override the app default
    for this call only (see TranslateRequest)."""
    provider: Optional[str] = None
    model: Optional[str] = None
    style_guide_id: Optional[str] = None


class CreateTextDocumentRequest(BaseModel):
    """Turn pasted copy into a first-class Document (one unit per paragraph),
    so subsequent text can be appended into the same comprehensive document."""
    title: str = Field(..., min_length=1)
    source_language: str = Field(..., example="en-US")
    target_language: str = Field(..., example="fr-FR")
    text: str = Field(..., min_length=1)
    method: TranslationMethod = TranslationMethod.AI
    provider: Optional[str] = None
    model: Optional[str] = None
    style_guide_id: Optional[str] = None
    # Review-grouping hint only ("paragraph" | "document"); units are always
    # split paragraph-wise regardless — see app/api/documents.py.
    segmentation: str = "paragraph"


class CreateUrlDocumentRequest(BaseModel):
    """Fetch a web page's readable text and translate it as a document — the
    workbench's "from URL" source."""
    url: str = Field(..., min_length=1)
    source_language: str = Field(..., example="en-US")
    target_language: str = Field(..., example="fr-FR")
    method: TranslationMethod = TranslationMethod.AI
    provider: Optional[str] = None
    model: Optional[str] = None
    style_guide_id: Optional[str] = None
    segmentation: str = "paragraph"
    title: Optional[str] = None


class AppendDocumentSegmentsRequest(BaseModel):
    """Append more source text to an existing document as further segments."""
    text: str = Field(..., min_length=1)
    provider: Optional[str] = None
    model: Optional[str] = None
    style_guide_id: Optional[str] = None


# ─── Phase 13 API request/response schemas ───────────────────────────────────

class CreateStyleGuideRequest(BaseModel):
    name: str
    version: str = "1.0"
    locale: Optional[str] = None
    voice_description: Optional[str] = None
    tone_attributes: Dict[str, Any] = Field(default_factory=dict)
    supersedes_id: Optional[str] = None
    created_by: Optional[str] = None


class CreateStyleGuideRuleRequest(BaseModel):
    rule_type: StyleRuleType
    rule_text: str
    severity: StyleRuleSeverity = StyleRuleSeverity.MINOR
    applies_to_locale: Optional[str] = None
    source_term: Optional[str] = None
    target_term: Optional[str] = None


class CreateGlossaryTermRequest(BaseModel):
    source_term: str
    target_term: Optional[str] = None
    locale: Optional[str] = None
    do_not_translate: bool = False
    notes: Optional[str] = None
    style_guide_id: Optional[str] = None
    # Ids of existing GlossaryTerm rows this term is preferred over (e.g. the
    # approved "workstation" term over a deprecated "workspace" one) —
    # wired as preferredOver graph edges at creation time, not stored as a
    # column (genuinely many-to-many, see GraphEdgeRow's docstring).
    preferred_over_term_ids: List[str] = Field(default_factory=list)


class CheckSourceRequest(BaseModel):
    """Source-language voice check (§9b.5) — score a draft against a style
    guide BEFORE translation, not just a translated unit after the fact."""
    text: str = Field(..., min_length=1, max_length=50000)
    language: str = Field(..., example="en-US")
    style_guide_id: Optional[str] = None


class CheckSourceResponse(BaseModel):
    tone_score: Optional[float] = None
    voice_score: Optional[float] = None
    overall_score: Optional[float] = None
    reasons: List[str] = Field(default_factory=list)
    style_guide_id: Optional[str] = None
    needs_review: bool = False


# ─── CMS Integration (app/core/cms_service.py, app/core/integrations/) ──────
# ROADMAP.md's "CMS push/pull content API" — Strapi is the first working
# provider; the request/response shape is provider-agnostic (Directus/
# Payload are prepared for, see app/core/integrations/factory.py) so this
# doesn't need to change when a second provider ships.

class CMSPushRequest(BaseModel):
    unit_id: str
    provider: str = "strapi"
    content_type: str = Field(..., example="articles")
    entry_id: str = Field(..., example="42")
    field_name: str = Field(..., example="body")
    # Which locale-variant of the entry to write — optional because not
    # every CMS project uses locale-per-entry (some map one Strapi entry
    # per language already); see CMSIntegration.push_field's docstring for
    # how each provider actually uses this.
    locale: Optional[str] = Field(None, example="fr")
    # Defaults to settings.cms_provenance_field when omitted.
    provenance_field: Optional[str] = None


class CMSPushResponse(BaseModel):
    deployment_id: str
    provider: str
    content_type: str
    entry_id: str
    field_name: str
    locale: Optional[str] = None
    provenance_field: str
    cms_response: Dict[str, Any] = Field(default_factory=dict)


class CMSPullResponse(BaseModel):
    provider: str
    content_type: str
    entry_id: str
    field_name: str
    locale: Optional[str] = None
    source_text: str
    # Hand this to POST /api/v1/translations as source_text's companion —
    # pulling and deciding how to translate are separate concerns (see
    # cms_service.pull_source_from_cms's docstring).
    source_id: str


# ── TMS Integration (Crowdin) — app/api/tms.py, app/core/tms_service.py ────

class TMSSendRequest(BaseModel):
    unit_id: str
    provider: Optional[str] = None                 # defaults to settings.tms_provider
    include_mt_draft: bool = True                  # add unit.target_text as a suggestion
    include_quality_note: bool = True              # attach latest score/flags as a comment


class TMSSendResponse(BaseModel):
    unit_id: str
    provider: str
    string_id: str
    created: bool                                  # was the source string newly created
    suggestion_added: bool
    comment_added: bool


class TMSWebhookResult(BaseModel):
    applied: bool
    unit_id: Optional[str] = None
    detail: str


class TMSStatusResponse(BaseModel):
    provider: str
    configured: bool
    project_id: Optional[str] = None
    detail: Optional[str] = None


# ── Repo Integration (GitHub) — app/api/github_integration.py,
# app/core/github_service.py ─────────────────────────────────────────────

class GitHubPullResponse(BaseModel):
    provider: str
    repo: str
    path: str
    ref: str
    source_text: str
    # Hand this to POST /api/v1/translations as source_text's companion —
    # same "pull just fetches text" split CMSPullResponse.source_id uses.
    source_id: str
    sha: Optional[str] = None


class GitHubPushRequest(BaseModel):
    unit_id: str
    provider: Optional[str] = None  # defaults to settings.repo_provider
    repo: str = Field(..., example="my-team/my-site")
    path: str = Field(..., example="content/fr/welcome.md")
    # Defaults to settings.github_base_branch when omitted.
    base: Optional[str] = None
    # Defaults to "content-provenance/{unit_id[:8]}" when omitted. Reusing a
    # branch name on a later call pushes a new commit onto the same PR
    # instead of opening a second one.
    branch: Optional[str] = None
    # Where the full ProvenanceRecord is written alongside the content, as
    # its own JSON file. Defaults to "{path}.provenance.json".
    provenance_path: Optional[str] = None


class GitHubPushResponse(BaseModel):
    deployment_id: str
    provider: str
    repo: str
    path: str
    provenance_path: str
    base: str
    branch: str
    pull_request_number: int
    pull_request_url: str
    pull_request_created: bool  # False if an already-open PR from this branch was reused


class GitHubExportRequest(BaseModel):
    project_id: str
    provider: Optional[str] = None
    repo: str = Field(..., example="my-team/my-site")
    # Where the single combined export document is written in the repo,
    # e.g. "translations/project-42.json". format picks json vs xliff.
    path: str = Field(..., example="translations/export.json")
    format: str = "json"  # "json" | "xliff"
    base: Optional[str] = None
    branch: Optional[str] = None


class GitHubExportResponse(BaseModel):
    provider: str
    repo: str
    path: str
    format: str
    unit_count: int
    base: str
    branch: str
    pull_request_number: int
    pull_request_url: str
    pull_request_created: bool


class GitHubStatusResponse(BaseModel):
    provider: str
    configured: bool
    api_base: Optional[str] = None
    detail: Optional[str] = None
