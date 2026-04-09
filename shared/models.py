"""
Pydantic message contracts and shared constants for the ETL pipeline.

Every agent reads one message type and writes the next — these classes
define exactly what data travels between agents via Azure Service Bus.
"""
from __future__ import annotations

from datetime import datetime
from typing import Any, Optional
from pydantic import BaseModel, Field
import uuid


# ---------------------------------------------------------------------------
# Pipeline status constants
# Used in Azure Table Storage, agent handlers, and the frontend JS.
# ---------------------------------------------------------------------------

class PipelineStatus:
    """
    String constants for pipeline run status values.

    Why not an Enum? Python Enum values don't serialize to plain strings by
    default, which complicates JSON responses and Table Storage writes.
    These constants give us type-safe names without that friction.
    """
    STARTED          = "STARTED"
    EXTRACT          = "EXTRACT"
    TRANSFORM        = "TRANSFORM"
    VALIDATE         = "VALIDATE"
    SAVE             = "SAVE"
    COMPLETED        = "COMPLETED"
    FAILED           = "FAILED"
    FAILED_VALIDATION = "FAILED_VALIDATION"


# ---------------------------------------------------------------------------
# Schema and report models
# ---------------------------------------------------------------------------

class ColumnSchema(BaseModel):
    source_name: str   # Original column name from the uploaded file
    semantic_name: str # Standardized snake_case name inferred by the LLM
    dtype: str         # "string" | "float" | "integer" | "date" | "boolean"


class InferredSchema(BaseModel):
    columns: list[ColumnSchema]
    row_count: int
    inferred_domain: str = "general"  # e.g. "accounts_payable", "procurement"


class ValidationReport(BaseModel):
    total_rows: int
    passed: int
    failed: int
    pass_rate: float          # 0.0 – 1.0
    rules_evaluated: int
    duplicate_invoices_found: int = 0
    rule_details: list[dict[str, Any]] = Field(default_factory=list)


class ChartSpec(BaseModel):
    chart_id: str
    title: str
    chart_type: str            # "bar" | "line" | "pie" | "scatter" | "heatmap"
    x_column: Optional[str] = None
    y_column: Optional[str] = None
    aggregation: str = "sum"   # "sum" | "count" | "mean" | "max" | "min"
    html_blob_path: str = ""
    png_blob_path: str = ""


# ---------------------------------------------------------------------------
# Pipeline message contracts
#
# Each agent receives one message type from Service Bus and publishes the
# next type. Fields are additive — later messages carry all earlier fields
# plus new output fields from that stage.
# ---------------------------------------------------------------------------

class PipelineMessage(BaseModel):
    """Base fields present in every pipeline message."""
    run_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    correlation_id: str = Field(default_factory=lambda: str(uuid.uuid4()))
    agent_target: str   # matches the Service Bus subscription SQL filter
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    user_prompt: str
    blob_name: str
    blob_url: str = ""
    file_type: str = ""  # "csv" | "xlsx" | "xls" | "json" | "tsv" | "pdf" | "docx" | "image"


class ExtractMessage(PipelineMessage):
    agent_target: str = "extract"


class TransformMessage(PipelineMessage):
    agent_target: str = "transform"
    raw_parquet_path: str
    schema: InferredSchema


class ValidateMessage(PipelineMessage):
    agent_target: str = "validate"
    raw_parquet_path: str
    transformed_parquet_path: str
    schema: InferredSchema
    transformations_applied: list[str] = Field(default_factory=list)
    rows_before: int = 0
    rows_after_dedup: int = 0


class SaveMessage(PipelineMessage):
    agent_target: str = "save"
    raw_parquet_path: str
    transformed_parquet_path: str
    validated_parquet_path: str
    rejected_parquet_path: str
    schema: InferredSchema
    validation_report: ValidationReport


class ChartMessage(PipelineMessage):
    agent_target: str = "charts"
    validated_parquet_path: str
    schema: InferredSchema
    validation_report: ValidationReport
