"""
Transformation Pipeline Module

A comprehensive, enterprise-grade transformation pipeline for PDF automation.
Supports multi-stage data processing with validation, error handling, and logging.

Architecture:
    1. Data Ingestion → 2. Validation → 3. Transformation → 4. Enrichment → 5. Output

Author: Senior AI/Python Developer
Version: 1.0.0
"""

from __future__ import annotations

import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, asdict, field
from datetime import datetime
from enum import Enum
from pathlib import Path
from typing import Any, Callable, Dict, Generic, List, Optional, TypeVar, Union
from uuid import uuid4

import pandas as pd
from pydantic import BaseModel, Field, validator


# ============================================================================
# LOGGING CONFIGURATION
# ============================================================================

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

if not logger.handlers:
    handler = logging.StreamHandler()
    formatter = logging.Formatter(
        "%(asctime)s - %(name)s - %(levelname)s - %(message)s"
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)


# ============================================================================
# ENUMS & CONSTANTS
# ============================================================================

class PipelineStage(str, Enum):
    """Pipeline execution stages."""
    INGESTION = "ingestion"
    VALIDATION = "validation"
    TRANSFORMATION = "transformation"
    ENRICHMENT = "enrichment"
    OUTPUT = "output"


class DataQuality(str, Enum):
    """Data quality metrics."""
    EXCELLENT = "excellent"  # 99-100%
    GOOD = "good"            # 90-98%
    ACCEPTABLE = "acceptable"  # 80-89%
    POOR = "poor"            # <80%


class ProcessingStatus(str, Enum):
    """Processing status indicators."""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


# ============================================================================
# DATA MODELS
# ============================================================================

class PipelineMetadata(BaseModel):
    """Metadata for pipeline execution."""
    pipeline_id: str = Field(default_factory=lambda: str(uuid4()))
    stage: PipelineStage
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    duration_seconds: float = 0.0
    records_processed: int = 0
    records_failed: int = 0
    status: ProcessingStatus = ProcessingStatus.PENDING
    error_message: Optional[str] = None

    class Config:
        use_enum_values = True


@dataclass
class ValidationResult:
    """Result of data validation."""
    is_valid: bool
    quality_score: float  # 0-100
    quality_level: DataQuality
    errors: List[str] = field(default_factory=list)
    warnings: List[str] = field(default_factory=list)
    total_records: int = 0
    valid_records: int = 0

    def __str__(self) -> str:
        return (
            f"ValidationResult(valid={self.is_valid}, score={self.quality_score}%, "
            f"level={self.quality_level}, records={self.valid_records}/{self.total_records})"
        )


@dataclass
class TransformationMetrics:
    """Metrics for transformation stage."""
    input_records: int = 0
    output_records: int = 0
    fields_added: int = 0
    fields_removed: int = 0
    transformations_applied: int = 0
    transformation_time: float = 0.0

    def get_retention_rate(self) -> float:
        """Calculate data retention rate."""
        return (
            (self.output_records / self.input_records * 100)
            if self.input_records > 0
            else 0.0
        )


class PipelineEvent(BaseModel):
    """Event emitted during pipeline execution."""
    event_id: str = Field(default_factory=lambda: str(uuid4()))
    stage: PipelineStage
    event_type: str
    message: str
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    metadata: Dict[str, Any] = Field(default_factory=dict)


# ============================================================================
# ABSTRACT BASE CLASSES
# ============================================================================

T = TypeVar("T")  # Generic input type
U = TypeVar("U")  # Generic output type


class PipelineComponent(ABC, Generic[T, U]):
    """Abstract base class for pipeline components."""

    def __init__(self, name: str):
        self.name = name
        self.is_enabled = True

    @abstractmethod
    def execute(self, data: T, context: Dict[str, Any] | None = None) -> U:
        """Execute the component."""
        pass

    @abstractmethod
    def validate_input(self, data: T) -> bool:
        """Validate input data."""
        pass

    @abstractmethod
    def get_metrics(self) -> Dict[str, Any]:
        """Return component metrics."""
        pass


# ============================================================================
# PIPELINE COMPONENTS
# ============================================================================

class DataIngestion(PipelineComponent[Dict[str, Any], pd.DataFrame]):
    """Stage 1: Data Ingestion Component"""

    def __init__(self):
        super().__init__("DataIngestion")
        self.metadata = PipelineMetadata(stage=PipelineStage.INGESTION)
        self.source_count = 0

    def execute(
        self, data: Dict[str, Any], context: Dict[str, Any] | None = None
    ) -> pd.DataFrame:
        """
        Ingest data from various sources into a normalized DataFrame.

        Args:
            data: Dictionary with keys 'records' (list) and optional 'source'
            context: Optional execution context

        Returns:
            Normalized pandas DataFrame
        """
        try:
            records = data.get("records", [])
            source = data.get("source", "unknown")

            logger.info(f"Ingesting {len(records)} records from source: {source}")

            df = pd.DataFrame(records)
            self.source_count = len(df)

            # Add metadata
            df["_ingestion_timestamp"] = datetime.utcnow()
            df["_source"] = source
            df["_record_id"] = [str(uuid4()) for _ in range(len(df))]

            self.metadata.records_processed = len(df)
            self.metadata.status = ProcessingStatus.COMPLETED

            logger.info(f"Successfully ingested {len(df)} records")
            return df

        except Exception as e:
            logger.error(f"Ingestion failed: {str(e)}")
            self.metadata.error_message = str(e)
            self.metadata.status = ProcessingStatus.FAILED
            raise

    def validate_input(self, data: Dict[str, Any]) -> bool:
        """Validate input has required structure."""
        return isinstance(data, dict) and "records" in data

    def get_metrics(self) -> Dict[str, Any]:
        """Return ingestion metrics."""
        return {"source_count": self.source_count, **asdict(self.metadata)}


class DataValidation(PipelineComponent[pd.DataFrame, pd.DataFrame]):
    """Stage 2: Data Validation Component"""

    def __init__(self, quality_threshold: float = 80.0):
        super().__init__("DataValidation")
        self.quality_threshold = quality_threshold
        self.validation_result: Optional[ValidationResult] = None

    def execute(
        self, data: pd.DataFrame, context: Dict[str, Any] | None = None
    ) -> pd.DataFrame:
        """
        Validate data quality and consistency.

        Args:
            data: DataFrame to validate
            context: Optional validation rules

        Returns:
            Validated DataFrame with quality flags
        """
        logger.info(f"Validating {len(data)} records")
        validation_rules = (context or {}).get("rules", {})

        # Initialize validation tracking
        errors = []
        warnings = []
        valid_count = 0

        # Data quality checks
        df = data.copy()

        # Check 1: Null values
        null_cols = df.isnull().sum()
        for col, count in null_cols[null_cols > 0].items():
            pct = (count / len(df)) * 100
            if pct > 30:
                errors.append(f"Column '{col}' has {pct:.1f}% null values")
            elif pct > 10:
                warnings.append(f"Column '{col}' has {pct:.1f}% null values")

        # Check 2: Duplicate records
        dup_count = df.duplicated().sum()
        if dup_count > 0:
            warnings.append(f"Found {dup_count} duplicate records")
            df = df.drop_duplicates().reset_index(drop=True)

        # Check 3: Data type consistency
        for col, expected_type in validation_rules.items():
            if col in df.columns:
                try:
                    df[col] = df[col].astype(expected_type)
                except (ValueError, TypeError):
                    errors.append(f"Column '{col}' cannot be converted to {expected_type}")

        # Calculate quality score
        valid_count = len(df) - (len([e for e in errors if "Column" in e]) * len(df) // 100)
        quality_score = (valid_count / len(data) * 100) if len(data) > 0 else 100.0

        # Determine quality level
        if quality_score >= 99:
            quality_level = DataQuality.EXCELLENT
        elif quality_score >= 90:
            quality_level = DataQuality.GOOD
        elif quality_score >= 80:
            quality_level = DataQuality.ACCEPTABLE
        else:
            quality_level = DataQuality.POOR

        # Create validation result
        self.validation_result = ValidationResult(
            is_valid=quality_score >= self.quality_threshold,
            quality_score=quality_score,
            quality_level=quality_level,
            errors=errors,
            warnings=warnings,
            total_records=len(data),
            valid_records=len(df),
        )

        logger.info(f"Validation complete: {self.validation_result}")

        if not self.validation_result.is_valid:
            logger.warning(f"Data quality below threshold ({quality_score}% < {self.quality_threshold}%)")

        df["_validation_passed"] = True
        return df

    def validate_input(self, data: pd.DataFrame) -> bool:
        """Validate input is a DataFrame."""
        return isinstance(data, pd.DataFrame) and len(data) > 0

    def get_metrics(self) -> Dict[str, Any]:
        """Return validation metrics."""
        if self.validation_result:
            return asdict(self.validation_result)
        return {}


class DataTransformation(PipelineComponent[pd.DataFrame, pd.DataFrame]):
    """Stage 3: Data Transformation Component"""

    def __init__(self):
        super().__init__("DataTransformation")
        self.metrics = TransformationMetrics()
        self.transformations: List[tuple[str, Callable]] = []

    def add_transformation(self, name: str, func: Callable[[pd.DataFrame], pd.DataFrame]) -> None:
        """Register a transformation function."""
        self.transformations.append((name, func))
        logger.info(f"Registered transformation: {name}")

    def execute(
        self, data: pd.DataFrame, context: Dict[str, Any] | None = None
    ) -> pd.DataFrame:
        """
        Apply transformations to data.

        Args:
            data: DataFrame to transform
            context: Optional transformation options

        Returns:
            Transformed DataFrame
        """
        logger.info(f"Transforming {len(data)} records with {len(self.transformations)} transformations")

        df = data.copy()
        self.metrics.input_records = len(data)
        self.metrics.fields_added = len(data.columns)

        # Apply registered transformations
        for name, func in self.transformations:
            try:
                df = func(df)
                self.metrics.transformations_applied += 1
                logger.info(f"Applied transformation: {name}")
            except Exception as e:
                logger.error(f"Transformation '{name}' failed: {str(e)}")
                raise

        self.metrics.output_records = len(df)
        self.metrics.fields_added = len(df.columns) - self.metrics.fields_added

        logger.info(
            f"Transformation complete. "
            f"Retention rate: {self.metrics.get_retention_rate():.1f}%"
        )

        return df

    def validate_input(self, data: pd.DataFrame) -> bool:
        """Validate input is a DataFrame."""
        return isinstance(data, pd.DataFrame)

    def get_metrics(self) -> Dict[str, Any]:
        """Return transformation metrics."""
        return asdict(self.metrics)


class DataEnrichment(PipelineComponent[pd.DataFrame, pd.DataFrame]):
    """Stage 4: Data Enrichment Component"""

    def __init__(self):
        super().__init__("DataEnrichment")
        self.enrichers: List[tuple[str, Callable]] = []
        self.enrichment_count = 0

    def add_enricher(self, name: str, func: Callable[[pd.DataFrame], pd.DataFrame]) -> None:
        """Register an enrichment function."""
        self.enrichers.append((name, func))
        logger.info(f"Registered enricher: {name}")

    def execute(
        self, data: pd.DataFrame, context: Dict[str, Any] | None = None
    ) -> pd.DataFrame:
        """
        Enrich data with additional information.

        Args:
            data: DataFrame to enrich
            context: Optional enrichment context

        Returns:
            Enriched DataFrame
        """
        logger.info(f"Enriching {len(data)} records")

        df = data.copy()

        for name, func in self.enrichers:
            try:
                df = func(df)
                self.enrichment_count += 1
                logger.info(f"Applied enricher: {name}")
            except Exception as e:
                logger.error(f"Enricher '{name}' failed: {str(e)}")
                continue

        df["_enriched_at"] = datetime.utcnow()
        logger.info(f"Enrichment complete. Applied {self.enrichment_count} enrichers")

        return df

    def validate_input(self, data: pd.DataFrame) -> bool:
        """Validate input is a DataFrame."""
        return isinstance(data, pd.DataFrame)

    def get_metrics(self) -> Dict[str, Any]:
        """Return enrichment metrics."""
        return {"enrichment_count": self.enrichment_count}


class DataOutput(PipelineComponent[pd.DataFrame, Dict[str, Any]]):
    """Stage 5: Data Output Component"""

    def __init__(self, output_formats: List[str] | None = None):
        super().__init__("DataOutput")
        self.output_formats = output_formats or ["json", "csv", "parquet"]
        self.output_paths: Dict[str, Path] = {}

    def execute(
        self, data: pd.DataFrame, context: Dict[str, Any] | None = None
    ) -> Dict[str, Any]:
        """
        Output data in multiple formats.

        Args:
            data: DataFrame to output
            context: Optional output directory

        Returns:
            Dictionary with output paths and metadata
        """
        logger.info(f"Outputting {len(data)} records in {len(self.output_formats)} formats")

        output_dir = Path(context.get("output_dir", "./output")) if context else Path("./output")
        output_dir.mkdir(parents=True, exist_ok=True)

        results = {
            "record_count": len(data),
            "output_dir": str(output_dir),
            "outputs": {},
            "timestamp": datetime.utcnow().isoformat(),
        }

        # JSON output
        if "json" in self.output_formats:
            json_path = output_dir / "output.json"
            data.to_json(json_path, orient="records", indent=2)
            results["outputs"]["json"] = str(json_path)
            logger.info(f"JSON output: {json_path}")

        # CSV output
        if "csv" in self.output_formats:
            csv_path = output_dir / "output.csv"
            data.to_csv(csv_path, index=False)
            results["outputs"]["csv"] = str(csv_path)
            logger.info(f"CSV output: {csv_path}")

        # Parquet output (efficient for large datasets)
        if "parquet" in self.output_formats:
            parquet_path = output_dir / "output.parquet"
            data.to_parquet(parquet_path, index=False)
            results["outputs"]["parquet"] = str(parquet_path)
            logger.info(f"Parquet output: {parquet_path}")

        return results

    def validate_input(self, data: pd.DataFrame) -> bool:
        """Validate input is a DataFrame."""
        return isinstance(data, pd.DataFrame)

    def get_metrics(self) -> Dict[str, Any]:
        """Return output metrics."""
        return {"formats": self.output_formats, "outputs": [str(p) for p in self.output_paths.values()]}


# ============================================================================
# MAIN PIPELINE ORCHESTRATOR
# ============================================================================

class TransformationPipeline:
    """
    Main pipeline orchestrator that coordinates all stages.

    Example:
        pipeline = TransformationPipeline("my_pipeline")
        pipeline.add_stage(ingestion)
        pipeline.add_stage(validation)
        pipeline.add_stage(transformation)
        result = pipeline.execute(data)
    """

    def __init__(self, name: str, enable_caching: bool = False):
        self.name = name
        self.stages: List[PipelineComponent] = []
        self.events: List[PipelineEvent] = []
        self.enable_caching = enable_caching
        self.cache: Dict[str, Any] = {}
        self.pipeline_metadata = {
            "name": name,
            "created_at": datetime.utcnow().isoformat(),
            "stages": [],
        }

        logger.info(f"Initialized pipeline: {name}")

    def add_stage(self, stage: PipelineComponent) -> TransformationPipeline:
        """Add a stage to the pipeline."""
        self.stages.append(stage)
        self.pipeline_metadata["stages"].append(stage.name)
        logger.info(f"Added stage: {stage.name}")
        return self

    def emit_event(
        self,
        stage: PipelineStage,
        event_type: str,
        message: str,
        metadata: Dict[str, Any] | None = None,
    ) -> None:
        """Emit a pipeline event."""
        event = PipelineEvent(
            stage=stage,
            event_type=event_type,
            message=message,
            metadata=metadata or {},
        )
        self.events.append(event)
        logger.info(f"Event: {event_type} - {message}")

    def execute(
        self, data: Any, context: Dict[str, Any] | None = None
    ) -> Dict[str, Any]:
        """
        Execute the full pipeline.

        Args:
            data: Input data for pipeline
            context: Optional execution context

        Returns:
            Pipeline execution result with metrics
        """
        logger.info(f"Starting pipeline execution: {self.name}")

        result = {
            "pipeline_name": self.name,
            "start_time": datetime.utcnow().isoformat(),
            "stages": {},
            "total_events": 0,
            "errors": [],
        }

        current_data = data

        for idx, stage in enumerate(self.stages):
            if not stage.is_enabled:
                logger.info(f"Skipping disabled stage: {stage.name}")
                continue

            try:
                logger.info(f"Executing stage {idx + 1}/{len(self.stages)}: {stage.name}")

                # Validate input
                if not stage.validate_input(current_data):
                    raise ValueError(f"Invalid input for stage: {stage.name}")

                # Execute stage
                current_data = stage.execute(current_data, context)

                # Collect metrics
                metrics = stage.get_metrics()
                result["stages"][stage.name] = metrics

                self.emit_event(
                    stage=stage.name,
                    event_type="stage_completed",
                    message=f"Stage {stage.name} completed successfully",
                    metadata=metrics,
                )

            except Exception as e:
                error_msg = f"Stage {stage.name} failed: {str(e)}"
                logger.error(error_msg)
                result["errors"].append(error_msg)
                self.emit_event(
                    stage=stage.name,
                    event_type="stage_failed",
                    message=error_msg,
                )
                raise

        result["end_time"] = datetime.utcnow().isoformat()
        result["total_events"] = len(self.events)
        result["final_data"] = current_data

        logger.info(f"Pipeline execution completed: {self.name}")
        return result

    def get_execution_report(self) -> Dict[str, Any]:
        """Generate a comprehensive execution report."""
        return {
            "pipeline": self.pipeline_metadata,
            "total_stages": len(self.stages),
            "total_events": len(self.events),
            "events": [e.dict() for e in self.events],
            "stage_metrics": {s.name: s.get_metrics() for s in self.stages},
        }


# ============================================================================
# HELPER FUNCTIONS
# ============================================================================

def create_standard_pipeline(name: str = "StandardPipeline") -> TransformationPipeline:
    """Create a standard pipeline with all stages configured."""
    pipeline = TransformationPipeline(name)

    # Add all stages
    pipeline.add_stage(DataIngestion())
    pipeline.add_stage(DataValidation(quality_threshold=80.0))

    # Configure transformation
    transformation = DataTransformation()
    transformation.add_transformation("normalize_whitespace", normalize_whitespace)
    transformation.add_transformation("standardize_datetime", standardize_datetime)
    transformation.add_transformation("clean_numeric_fields", clean_numeric_fields)
    pipeline.add_stage(transformation)

    # Configure enrichment
    enrichment = DataEnrichment()
    enrichment.add_enricher("add_calculated_fields", add_calculated_fields)
    enrichment.add_enricher("add_categorization", add_categorization)
    pipeline.add_stage(enrichment)

    # Add output
    pipeline.add_stage(DataOutput())

    return pipeline


# ============================================================================
# TRANSFORMATION & ENRICHMENT FUNCTIONS
# ============================================================================

def normalize_whitespace(df: pd.DataFrame) -> pd.DataFrame:
    """Normalize whitespace in string columns."""
    for col in df.select_dtypes(include=['object']).columns:
        if col.startswith("_"):
            continue
        df[col] = df[col].str.strip().str.replace(r'\s+', ' ', regex=True)
    return df


def standardize_datetime(df: pd.DataFrame) -> pd.DataFrame:
    """Standardize datetime columns."""
    datetime_cols = df.select_dtypes(include=['datetime64']).columns
    for col in datetime_cols:
        df[col] = pd.to_datetime(df[col]).dt.strftime("%Y-%m-%d %H:%M:%S")
    return df


def clean_numeric_fields(df: pd.DataFrame) -> pd.DataFrame:
    """Clean and standardize numeric fields."""
    for col in df.select_dtypes(include=['number']).columns:
        if col.startswith("_"):
            continue
        df[col] = pd.to_numeric(df[col], errors='coerce').round(2)
    return df


def add_calculated_fields(df: pd.DataFrame) -> pd.DataFrame:
    """Add calculated fields based on existing data."""
    if 'amount' in df.columns:
        df['amount_category'] = pd.cut(
            df['amount'],
            bins=[0, 100, 1000, float('inf')],
            labels=['small', 'medium', 'large']
        )
    if 'date' in df.columns:
        df['month'] = pd.to_datetime(df['date'], errors='coerce').dt.strftime('%Y-%m')
    return df


def add_categorization(df: pd.DataFrame) -> pd.DataFrame:
    """Add data categorization."""
    if 'status' in df.columns:
        df['status_normalized'] = df['status'].str.lower().str.replace(r'[_-]', ' ', regex=True)
    return df
