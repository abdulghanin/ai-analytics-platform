"""
Analytics API endpoints.
Provides KPI dashboards, statistical forecasting, anomaly detection,
and AI-powered chart generation.
"""
import uuid
from typing import List, Optional

import numpy as np
import pandas as pd
import structlog
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import CurrentUser
from app.core.config import settings
from app.core.database import get_db
from app.core.redis import CacheService, get_redis
from app.models import Conversation, DataRow, Document, DocumentStatus, Message, SavedChart
from app.pipelines.rag_pipeline import ChartGenerationService
from app.schemas import (
    AnomalyPoint,
    ChartGenerationRequest,
    ChartGenerationResponse,
    DashboardSummary,
    ForecastPoint,
    InsightItem,
    KPIMetric,
)

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/analytics", tags=["Analytics"])


async def get_cache() -> CacheService:
    return CacheService(await get_redis(), prefix="analytics")


def parse_numeric_value(value) -> Optional[float]:
    """Parse spreadsheet-style numeric values stored as JSON strings."""
    if value is None:
        return None
    if isinstance(value, (int, float, np.integer, np.floating)):
        if pd.isna(value):
            return None
        return float(value)

    text = str(value).strip()
    if not text:
        return None

    text = (
        text.replace(",", "")
        .replace("٬", "")
        .replace("\u00a0", "")
        .replace("%", "")
        .strip()
    )
    if text.startswith("(") and text.endswith(")"):
        text = f"-{text[1:-1]}"

    try:
        return float(text)
    except ValueError:
        return None


@router.get(
    "/dashboard",
    response_model=DashboardSummary,
    summary="Get main dashboard summary",
)
async def get_dashboard(
    user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    """
    Return aggregated dashboard metrics:
    - Document and conversation counts
    - Total data rows ingested
    - Sample KPI metrics
    - Recent AI insights
    """
    cache_key = f"{user.id}:dashboard"
    cache = await get_cache()
    cached = await cache.get(cache_key)
    if cached:
        return cached

    # Document count
    doc_count = await db.scalar(
        select(func.count(Document.id))
        .where(Document.owner_id == user.id)
        .where(Document.status == DocumentStatus.READY)
    )

    # Conversation count
    conv_count = await db.scalar(
        select(func.count(Conversation.id))
        .where(Conversation.user_id == user.id)
    )

    # Total data rows
    row_count = await db.scalar(
        select(func.count(DataRow.id))
        .join(Document, DataRow.document_id == Document.id)
        .where(Document.owner_id == user.id)
    )

    kpis = [
        KPIMetric(
            label="Total Documents",
            label_ar="إجمالي الوثائق",
            value=float(doc_count or 0),
            unit="docs",
            trend="up",
            icon="file-text",
        ),
        KPIMetric(
            label="Data Records",
            label_ar="سجلات البيانات",
            value=float(row_count or 0),
            unit="rows",
            trend="up",
            icon="database",
        ),
        KPIMetric(
            label="AI Conversations",
            label_ar="محادثات الذكاء الاصطناعي",
            value=float(conv_count or 0),
            unit="sessions",
            trend="up",
            icon="message-circle",
        ),
    ]

    insights = [
        InsightItem(
            type="summary",
            content=f"You have {doc_count} documents with {row_count:,} data records ready for analysis.",
            content_ar=f"لديك {doc_count} وثيقة مع {row_count:,} سجل بيانات جاهز للتحليل.",
            confidence=1.0,
        )
    ]

    response = DashboardSummary(
        kpis=kpis,
        recent_insights=insights,
        document_count=doc_count or 0,
        conversation_count=conv_count or 0,
        total_data_rows=row_count or 0,
    )
    await cache.set(cache_key, response.model_dump(mode="json"), ttl=settings.ANALYTICS_CACHE_TTL)
    return response


@router.get(
    "/documents/{document_id}/stats",
    summary="Get statistical analysis for a document",
)
async def get_document_stats(
    document_id: uuid.UUID,
    column: Optional[str] = Query(None, description="Specific column to analyze"),
    user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    """
    Return descriptive statistics for a document's tabular data.
    Includes mean, median, std dev, percentiles, and distribution info.
    """
    cache_key = f"{user.id}:stats:{document_id}:{column or 'all'}"
    cache = await get_cache()
    cached = await cache.get(cache_key)
    if cached:
        return cached

    doc = await db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if doc.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    # Load data rows
    result = await db.execute(
        select(DataRow.data)
        .where(DataRow.document_id == document_id)
        .limit(10000)
    )
    rows = [r[0] for r in result.all()]

    if not rows:
        return {"message": "No data available for this document"}

    df = pd.DataFrame(rows)

    # Filter to numeric columns
    numeric_cols = df.select_dtypes(include=[np.number]).columns.tolist()
    for col in df.columns:
        if col not in numeric_cols:
            numeric_series = df[col].map(parse_numeric_value)
            if numeric_series.notna().sum() > len(df) * 0.5:
                df[col] = numeric_series
                numeric_cols.append(col)

    if column and column in df.columns:
        analysis_cols = [column]
    else:
        analysis_cols = numeric_cols[:10]  # Max 10 columns

    stats = {}
    for col in analysis_cols:
        series = df[col].map(parse_numeric_value).dropna()
        if len(series) < 2:
            continue
        stats[col] = {
            "count": int(series.count()),
            "mean": float(series.mean()),
            "median": float(series.median()),
            "std": float(series.std()),
            "min": float(series.min()),
            "max": float(series.max()),
            "q25": float(series.quantile(0.25)),
            "q75": float(series.quantile(0.75)),
            "skewness": float(series.skew()),
            "kurtosis": float(series.kurtosis()),
        }

    response = {
        "document_id": str(document_id),
        "total_rows": len(df),
        "numeric_columns": numeric_cols,
        "statistics": stats,
    }
    await cache.set(cache_key, response, ttl=settings.ANALYTICS_CACHE_TTL)
    return response


@router.get(
    "/documents/{document_id}/forecast",
    summary="Forecast future values for a numeric column",
)
async def get_forecast(
    document_id: uuid.UUID,
    column: str = Query(..., description="Column to forecast"),
    periods: int = Query(default=6, ge=1, le=24),
    user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    """
    Simple time-series forecasting using exponential smoothing.
    Returns historical + forecast data points with confidence intervals.
    """
    cache_key = f"{user.id}:forecast:{document_id}:{column}:{periods}"
    cache = await get_cache()
    cached = await cache.get(cache_key)
    if cached:
        return cached

    doc = await db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if doc.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    result = await db.execute(
        select(DataRow.data, DataRow.row_index)
        .where(DataRow.document_id == document_id)
        .order_by(DataRow.row_index)
        .limit(1000)
    )
    rows = result.all()

    if not rows:
        raise HTTPException(status_code=404, detail="No data available")

    values = []
    for row_data, _ in rows:
        val = parse_numeric_value(row_data.get(column))
        if val is not None:
            values.append(val)

    if len(values) < 3:
        raise HTTPException(
            status_code=400,
            detail=f"Column '{column}' has insufficient numeric data for forecasting"
        )

    # Exponential Weighted Moving Average forecast
    series = pd.Series(values)
    alpha = 0.3
    smoothed = series.ewm(alpha=alpha, adjust=False).mean()
    last_smoothed = smoothed.iloc[-1]
    std = series.std()

    # Historical points
    historical = [
        ForecastPoint(period=str(i + 1), value=round(v, 4), is_forecast=False)
        for i, v in enumerate(values[-24:])  # Last 24 for chart readability
    ]

    # Forecast points with widening confidence interval
    forecasts = []
    for i in range(1, periods + 1):
        trend = smoothed.diff().mean() or 0
        predicted = last_smoothed + (trend * i)
        uncertainty = std * (0.5 + 0.1 * i)
        forecasts.append(ForecastPoint(
            period=f"F{i}",
            value=round(predicted, 4),
            lower_bound=round(predicted - 1.96 * uncertainty, 4),
            upper_bound=round(predicted + 1.96 * uncertainty, 4),
            is_forecast=True,
        ))

    response = {
        "column": column,
        "document_id": str(document_id),
        "historical": [p.model_dump(mode="json") for p in historical],
        "forecast": [p.model_dump(mode="json") for p in forecasts],
        "model": "Exponential Weighted Moving Average",
        "alpha": alpha,
    }
    await cache.set(cache_key, response, ttl=settings.ANALYTICS_CACHE_TTL)
    return response


@router.get(
    "/documents/{document_id}/anomalies",
    summary="Detect anomalies in a numeric column",
)
async def detect_anomalies(
    document_id: uuid.UUID,
    column: str = Query(..., description="Column to analyze"),
    threshold: float = Query(default=2.5, ge=1.0, le=5.0, description="Z-score threshold"),
    user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    """
    Statistical anomaly detection using Z-score method.
    Returns data points that deviate significantly from the mean.
    """
    cache_key = f"{user.id}:anomalies:{document_id}:{column}:{threshold}"
    cache = await get_cache()
    cached = await cache.get(cache_key)
    if cached:
        return cached

    doc = await db.get(Document, document_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Document not found")
    if doc.owner_id != user.id:
        raise HTTPException(status_code=403, detail="Access denied")

    result = await db.execute(
        select(DataRow.data, DataRow.row_index)
        .where(DataRow.document_id == document_id)
        .order_by(DataRow.row_index)
        .limit(5000)
    )
    rows = result.all()

    indexed_values = []
    for row_data, row_idx in rows:
        val = parse_numeric_value(row_data.get(column))
        if val is not None:
            indexed_values.append((row_idx, val))

    if not indexed_values:
        raise HTTPException(status_code=400, detail=f"No numeric data in column '{column}'")

    indices, values = zip(*indexed_values)
    series = np.array(values)
    mean = np.mean(series)
    std = np.std(series)

    anomalies = []
    for idx, val in zip(indices, series):
        z_score = abs((val - mean) / std) if std > 0 else 0
        if z_score > threshold:
            deviation_pct = ((val - mean) / abs(mean) * 100) if mean != 0 else 0
            severity = "high" if z_score > threshold * 1.5 else "medium" if z_score > threshold * 1.2 else "low"
            anomalies.append(AnomalyPoint(
                index=int(idx),
                value=round(val, 4),
                expected_value=round(float(mean), 4),
                deviation_pct=round(deviation_pct, 2),
                severity=severity,
            ))

    response = {
        "column": column,
        "document_id": str(document_id),
        "total_records": len(values),
        "anomaly_count": len(anomalies),
        "mean": round(float(mean), 4),
        "std": round(float(std), 4),
        "threshold": threshold,
        "anomalies": [a.model_dump() for a in anomalies],
    }
    await cache.set(cache_key, response, ttl=settings.ANALYTICS_CACHE_TTL)
    return response


@router.post(
    "/charts/generate",
    response_model=ChartGenerationResponse,
    summary="Generate AI-powered ECharts configuration",
)
async def generate_chart(
    request: ChartGenerationRequest,
    user: CurrentUser = None,
    db: AsyncSession = Depends(get_db),
):
    """
    Generate a complete Apache ECharts configuration from a natural language query.
    The chart is grounded in actual data from the specified document.
    """
    try:
        service = ChartGenerationService()
        result = await service.generate(
            query=request.query,
            document_id=str(request.document_id) if request.document_id else None,
            owner_id=str(user.id),
            language=request.language,
        )

        return ChartGenerationResponse(
            chart_type=result.get("chart_type", "bar"),
            title=result.get("title", "Chart"),
            title_ar=result.get("title_ar"),
            echarts_config=result.get("echarts_config", {}),
            data_summary=result.get("data_summary", ""),
            data_summary_ar=result.get("data_summary_ar"),
        )

    except Exception as e:
        logger.error("Chart generation failed", error=str(e))
        raise HTTPException(
            status_code=500,
            detail=f"Chart generation failed: {str(e)}"
        )
