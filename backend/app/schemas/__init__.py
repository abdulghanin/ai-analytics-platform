"""
Pydantic v2 schemas for request/response validation.
Organized by domain: auth, user, document, conversation, analytics.
"""
from datetime import datetime
from typing import Any, List, Optional
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator


# ─── Base ──────────────────────────────────────────────────────

class APIResponse(BaseModel):
    """Standard API response envelope."""
    success: bool = True
    message: str = "OK"
    data: Optional[Any] = None


class PaginatedResponse(BaseModel):
    """Standard paginated response."""
    items: List[Any]
    total: int
    page: int
    page_size: int
    total_pages: int


# ─── Auth Schemas ──────────────────────────────────────────────

class LoginRequest(BaseModel):
    email: EmailStr
    password: str = Field(..., min_length=8)


class RegisterRequest(BaseModel):
    email: EmailStr
    username: str = Field(..., min_length=3, max_length=50, pattern=r"^[a-zA-Z0-9_-]+$")
    full_name: str = Field(..., min_length=2, max_length=255)
    full_name_ar: Optional[str] = Field(None, max_length=255)
    password: str = Field(..., min_length=8, max_length=128)
    organization: Optional[str] = None
    preferred_language: str = Field(default="en", pattern=r"^(en|ar)$")

    @field_validator("password")
    @classmethod
    def password_strength(cls, v: str) -> str:
        if not any(c.isupper() for c in v):
            raise ValueError("Password must contain at least one uppercase letter")
        if not any(c.isdigit() for c in v):
            raise ValueError("Password must contain at least one digit")
        return v


class TokenResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int  # seconds


class RefreshTokenRequest(BaseModel):
    refresh_token: str


# ─── User Schemas ──────────────────────────────────────────────

class UserProfile(BaseModel):
    id: UUID
    email: str
    username: str
    full_name: str
    full_name_ar: Optional[str] = None
    role: str
    preferred_language: str
    organization: Optional[str] = None
    avatar_url: Optional[str] = None
    is_active: bool
    is_verified: bool
    last_login_at: Optional[datetime] = None
    created_at: datetime

    model_config = {"from_attributes": True}


class UpdateProfileRequest(BaseModel):
    full_name: Optional[str] = Field(None, min_length=2, max_length=255)
    full_name_ar: Optional[str] = Field(None, max_length=255)
    organization: Optional[str] = None
    preferred_language: Optional[str] = Field(None, pattern=r"^(en|ar)$")


# ─── Document Schemas ──────────────────────────────────────────

class DocumentUploadResponse(BaseModel):
    id: UUID
    filename: str
    original_filename: str
    file_type: str
    file_size: int
    status: str
    created_at: datetime

    model_config = {"from_attributes": True}


class DocumentDetail(BaseModel):
    id: UUID
    filename: str
    original_filename: str
    file_type: str
    file_size: int
    status: str
    language: str
    page_count: Optional[int] = None
    row_count: Optional[int] = None
    column_count: Optional[int] = None
    chunk_count: Optional[int] = None
    schema_info: Optional[dict] = None
    summary: Optional[str] = None
    summary_ar: Optional[str] = None
    tags: Optional[list] = None
    error_message: Optional[str] = None
    processing_time_seconds: Optional[float] = None
    processing_progress: Optional[int] = None
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class DocumentListItem(BaseModel):
    id: UUID
    original_filename: str
    file_type: str
    file_size: int
    status: str
    row_count: Optional[int] = None
    chunk_count: Optional[int] = None
    processing_progress: Optional[int] = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ─── Conversation Schemas ──────────────────────────────────────

class CreateConversationRequest(BaseModel):
    title: Optional[str] = None
    language: str = Field(default="en", pattern=r"^(en|ar)$")
    document_ids: Optional[List[UUID]] = None


class ConversationSummary(BaseModel):
    id: UUID
    title: Optional[str] = None
    language: str
    status: str
    document_ids: Optional[list] = None
    total_input_tokens: int
    total_output_tokens: int
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}


class ChatRequest(BaseModel):
    conversation_id: UUID
    message: str = Field(..., min_length=1, max_length=8000)
    language: Optional[str] = Field(None, pattern=r"^(en|ar)$")
    document_ids: Optional[List[UUID]] = None  # override conversation scope


class Citation(BaseModel):
    document_id: UUID
    document_name: str
    chunk_index: int
    page_number: Optional[int] = None
    content_preview: str
    relevance_score: float


class MessageResponse(BaseModel):
    id: UUID
    role: str
    content: str
    language: str
    citations: Optional[List[Citation]] = None
    chart_config: Optional[dict] = None
    input_tokens: Optional[int] = None
    output_tokens: Optional[int] = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ─── Analytics Schemas ─────────────────────────────────────────

class KPIMetric(BaseModel):
    label: str
    label_ar: str
    value: float
    unit: Optional[str] = None
    change_pct: Optional[float] = None
    trend: Optional[str] = None  # "up" | "down" | "flat"
    icon: Optional[str] = None


class ForecastPoint(BaseModel):
    period: str
    value: float
    lower_bound: Optional[float] = None
    upper_bound: Optional[float] = None
    is_forecast: bool = False


class AnomalyPoint(BaseModel):
    index: int
    value: float
    expected_value: float
    deviation_pct: float
    severity: str  # "low" | "medium" | "high"


class InsightItem(BaseModel):
    type: str  # "trend" | "anomaly" | "forecast" | "summary"
    content: str
    content_ar: str
    confidence: float
    metadata: Optional[dict] = None


class ChartGenerationRequest(BaseModel):
    document_id: Optional[UUID] = None
    query: str = Field(..., min_length=5, max_length=2000)
    chart_type: Optional[str] = None
    language: str = Field(default="en", pattern=r"^(en|ar)$")


class ChartGenerationResponse(BaseModel):
    chart_type: str
    title: str
    title_ar: Optional[str] = None
    echarts_config: dict
    data_summary: str
    data_summary_ar: Optional[str] = None


class DashboardSummary(BaseModel):
    kpis: List[KPIMetric]
    recent_insights: List[InsightItem]
    document_count: int
    conversation_count: int
    total_data_rows: int
