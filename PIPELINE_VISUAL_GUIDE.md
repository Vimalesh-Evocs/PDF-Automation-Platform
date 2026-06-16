# Transformation Pipeline - Visual Architecture & Data Flow

## System Architecture Diagram

```
╔═══════════════════════════════════════════════════════════════════════════╗
║                    TRANSFORMATION PIPELINE SYSTEM                          ║
╚═══════════════════════════════════════════════════════════════════════════╝

┌─────────────────────────────────────────────────────────────────────────────┐
│                              DATA SOURCES                                   │
│  ┌─────────┐  ┌─────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐       │
│  │   PDF   │  │  CSV    │  │  JSON    │  │ Database │  │   APIs   │       │
│  └─────────┘  └─────────┘  └──────────┘  └──────────┘  └──────────┘       │
└────────────────────────┬────────────────────────────────────────────────────┘
                         │
                         ▼
        ╔════════════════════════════════════════════╗
        ║  TRANSFORMATION PIPELINE ORCHESTRATOR      ║
        ╠════════════════════════════════════════════╣
        ║  • Event Management                        ║
        ║  • Metrics Collection                      ║
        ║  • Error Handling                          ║
        ║  • Caching & Optimization                  ║
        ║  • Report Generation                       ║
        ╚────────────────┬─────────────────────────────╝
                         │
        ┌────────────────┼────────────────┐
        │                │                │
        ▼                ▼                ▼
   ┌──────────┐    ┌──────────┐    ┌──────────┐
   │ Ingestion│    │Validation│    │Transform │
   │ Component│    │Component │    │Component │
   └──────────┘    └──────────┘    └──────────┘
        │                │                │
        │ Input: Dict    │ Input: DF      │ Input: DF
        │ Output: DF     │ Output: DF     │ Output: DF
        │ Meta: +3cols   │ Quality Score  │ Business Logic
        │                │ + Flags        │ + Features
        └────────────────┼────────────────┘
                         │
        ┌────────────────┼────────────────┐
        │                │                │
        ▼                ▼                ▼
    ┌──────────┐   ┌──────────┐    ┌──────────┐
    │Enrichment│   │  Output  │    │ Metrics  │
    │Component │   │Component │    │ Tracking │
    └──────────┘   └──────────┘    └──────────┘
        │                │                │
        │ Input: DF      │ Input: DF      │ Events Log
        │ Output: DF     │ Output: Dict   │ Metrics/Stage
        │ + Calculated   │ JSON, CSV      │ Timestamps
        │ + Categories   │ Parquet        │
        └────────────────┼────────────────┘
                         │
        ┌────────────────┴────────────────┐
        │                                 │
        ▼                                 ▼
    ┌──────────────┐            ┌────────────────┐
    │ OUTPUT DATA  │            │ EXECUTION      │
    │              │            │ REPORT         │
    │ • JSON       │            │                │
    │ • CSV        │            │ • Metrics      │
    │ • Parquet    │            │ • Events       │
    └──────────────┘            │ • Errors       │
                                └────────────────┘
```

---

## Data Flow Through Pipeline

```
STAGE 1: DATA INGESTION
═════════════════════════════════════════════════════════════════════════════

Input Records (List of Dict):
[
    {"invoice_id": "INV-1001", "amount": 1000, "status": "pending"},
    {"invoice_id": "INV-1002", "amount": 2500, "status": "completed"},
    ...
]
                                    │
                                    ▼
                        ┌───────────────────────┐
                        │ Create DataFrame      │
                        │ Normalize structure   │
                        │ Add metadata columns  │
                        └───────────────────────┘
                                    │
                                    ▼
Output DataFrame (with metadata):
┌──────────────┬────────┬────────┬──────────────────┬──────────────┬──────────────┐
│invoice_id    │amount  │status  │_record_id        │_source       │_ingestion_ts │
├──────────────┼────────┼────────┼──────────────────┼──────────────┼──────────────┤
│INV-1001      │1000    │pending │uuid-1234-5678... │crm_system    │2024-06-12... │
│INV-1002      │2500    │compl.. │uuid-1234-5679... │crm_system    │2024-06-12... │
└──────────────┴────────┴────────┴──────────────────┴──────────────┴──────────────┘


STAGE 2: DATA VALIDATION
═════════════════════════════════════════════════════════════════════════════

Quality Checks:
├─ Null Values: Check % of missing data per column
├─ Duplicates: Identify and flag duplicate rows
├─ Data Types: Validate column types match expected
└─ Custom Rules: Apply domain-specific validations

Quality Scoring:
┌─────────────────────────────────────────────┐
│ Valid Records: 98/100 (98%)                 │
│ Quality Score: 98%                          │
│ Quality Level: EXCELLENT ★★★★★             │
│ Errors: 0                                   │
│ Warnings: 2 (potential issues)              │
└─────────────────────────────────────────────┘

Output DataFrame (with validation flag):
┌──────────────┬────────┬────────┬───────────────────────┬──────────────┐
│invoice_id    │amount  │status  │_validation_passed     │(other cols)  │
├──────────────┼────────┼────────┼───────────────────────┼──────────────┤
│INV-1001      │1000    │pending │True                   │...           │
│INV-1002      │2500    │compl.. │True                   │...           │
└──────────────┴────────┴────────┴───────────────────────┴──────────────┘


STAGE 3: TRANSFORMATION
═════════════════════════════════════════════════════════════════════════════

Applied Transformations:
┌─────────────────────────────────────────────────┐
│ 1. Normalize Whitespace                         │
│    "  status  " → "status"                      │
│                                                 │
│ 2. Standardize DateTime                         │
│    "2024-06-12T10:30:00" → normalized format    │
│                                                 │
│ 3. Clean Numeric Fields                         │
│    1000.00456 → 1000.00                         │
│                                                 │
│ 4. Custom: Calculate Total                      │
│    total = amount + tax                         │
│                                                 │
│ 5. Custom: Add Category                         │
│    amount < 1000 → 'small'                      │
└─────────────────────────────────────────────────┘

Transformation Metrics:
├─ Input Records: 100
├─ Output Records: 100
├─ Retention Rate: 100%
├─ Transformations Applied: 5
└─ Fields Modified: 7


STAGE 4: DATA ENRICHMENT
═════════════════════════════════════════════════════════════════════════════

Applied Enrichers:
┌─────────────────────────────────────────────────┐
│ 1. Add Calculated Fields                        │
│    • amount_category (small/medium/large)       │
│    • month (from date)                          │
│    • year (from date)                           │
│                                                 │
│ 2. Add Categorization                           │
│    • status_normalized (standardized values)    │
│    • priority (high/medium/low)                 │
│                                                 │
│ 3. Add Segment Info                             │
│    • customer_segment (based on amount)         │
│    • risk_score (calculated)                    │
└─────────────────────────────────────────────────┘

Output DataFrame (enriched):
┌──────────────┬────────┬─────────────────┬──────────────┬────────────┬──────────────┐
│invoice_id    │amount  │amount_category  │customer_seg  │risk_score  │_enriched_at  │
├──────────────┼────────┼─────────────────┼──────────────┼────────────┼──────────────┤
│INV-1001      │1000    │medium           │standard      │75.5        │2024-06-12... │
│INV-1002      │2500    │large            │premium       │125.0       │2024-06-12... │
└──────────────┴────────┴─────────────────┴──────────────┴────────────┴──────────────┘


STAGE 5: OUTPUT
═════════════════════════════════════════════════════════════════════════════

Export to Multiple Formats:

┌─────────────┐    ┌──────────┐    ┌─────────────┐
│   JSON      │    │   CSV    │    │  Parquet    │
├─────────────┤    ├──────────┤    ├─────────────┤
│{            │    │id,amt... │    │ Binary      │
│  "records": │    │INV-1001, │    │ Columnar    │
│  [          │    │1000,...  │    │ Format      │
│    {        │    │INV-1002, │    │             │
│      "id":  │    │2500,...  │    │ Size:       │
│      "..." │    │...       │    │ 45KB        │
│    }       │    └──────────┘    │ (vs 120KB   │
│  ]         │                    │  for JSON)  │
│}           │    Size: 85KB      └─────────────┘
└─────────────┘    Size: 62KB

Results Summary:
┌──────────────────────────────────────────────────┐
│ Records Processed: 100                           │
│ Output Formats: 3                                │
│ Output Directory: ./output/                      │
│ Total Processing Time: 2.3 seconds              │
│ Status: COMPLETED                                │
└──────────────────────────────────────────────────┘
```

---

## Component Interaction Diagram

```
┌─────────────────────────────────────────────────────────────────────────┐
│                        TransformationPipeline                            │
│                       (Orchestrator/Coordinator)                         │
│                                                                          │
│  Properties:                                                             │
│  • stages: List[PipelineComponent]                                      │
│  • events: List[PipelineEvent]                                          │
│  • cache: Dict[str, Any]                                                │
│  • metadata: Dict                                                        │
│                                                                          │
│  Methods:                                                                │
│  • add_stage(stage) → Register stage                                    │
│  • execute(data, context) → Run pipeline                                │
│  • emit_event(...) → Log events                                         │
│  • get_execution_report() → Metrics                                     │
│                                                                          │
└──────────────────┬──────────────────────────────────────────────────────┘
                   │
    ┌──────────────┼──────────────┐
    │              │              │
    ▼              ▼              ▼
┌──────────┐ ┌──────────┐ ┌──────────────┐
│DataIngest│ │DataValid │ │DataTransform │
│          │ │          │ │              │
│• execute │ │• execute │ │• add_trans   │
│• validate│ │• validate│ │• execute     │
│• metrics │ │• metrics │ │• metrics     │
└──────────┘ └──────────┘ └──────────────┘
    │              │              │
    └──────────────┼──────────────┘
                   │
    ┌──────────────┼──────────────┐
    │              │              │
    ▼              ▼              ▼
┌──────────────┐ ┌──────────┐ ┌──────────┐
│DataEnrichment│ │DataOutput│ │  Metrics │
│              │ │          │ │ Tracker  │
│• add_enricher│ │• execute │ │          │
│• execute     │ │• validate│ │• records │
│• metrics     │ │• metrics │ │• timing  │
└──────────────┘ └──────────┘ └──────────┘


EXECUTION SEQUENCE
═════════════════════════════════════════════════════════════════════════════

1. Pipeline.execute(data) called
   │
   ▼
2. Loop through stages sequentially:
   │
   ├─→ Stage 1 (DataIngestion)
   │   ├─ validate_input(data)
   │   ├─ execute(data, context)
   │   ├─ Emit event: "stage_completed"
   │   └─ Store metrics
   │
   ├─→ Stage 2 (DataValidation)
   │   ├─ validate_input(prev_output)
   │   ├─ execute(prev_output, context)
   │   ├─ Emit event: "stage_completed"
   │   └─ Store metrics
   │
   ├─→ Stage 3 (DataTransformation)
   │   ├─ validate_input(prev_output)
   │   ├─ execute(prev_output, context)
   │   ├─ Emit event: "stage_completed"
   │   └─ Store metrics
   │
   ├─→ Stage 4 (DataEnrichment)
   │   ├─ validate_input(prev_output)
   │   ├─ execute(prev_output, context)
   │   ├─ Emit event: "stage_completed"
   │   └─ Store metrics
   │
   └─→ Stage 5 (DataOutput)
       ├─ validate_input(prev_output)
       ├─ execute(prev_output, context)
       ├─ Emit event: "stage_completed"
       └─ Store metrics
   │
   ▼
3. Aggregate results and metrics
   │
   ▼
4. Return execution report with:
   ├─ final_data (processed DataFrame)
   ├─ stages (metrics per stage)
   ├─ events (all events)
   └─ errors (if any)
```

---

## Quality Score Progression

```
SAMPLE DATA QUALITY THROUGH PIPELINE
═════════════════════════════════════════════════════════════════════════════

Stage 1: INGESTION
  Quality: 100% (new data, no issues yet)
  │
  ├─ Raw Records: 100
  ├─ Metadata Added: ✓
  └─ Record IDs Generated: ✓

  After Ingestion Score: 100%
  ██████████ EXCELLENT

Stage 2: VALIDATION
  Quality Checks: ✓
  │
  ├─ Null Value Check: 2 records with <10% nulls
  ├─ Duplicate Check: 0 duplicates found
  ├─ Type Check: All types valid
  └─ Custom Rules: All passed

  After Validation Score: 98%
  ██████████ EXCELLENT

Stage 3: TRANSFORMATION
  Transformations Applied: 5
  │
  ├─ Normalization: ✓
  ├─ Standardization: ✓
  ├─ Cleaning: ✓
  ├─ Feature Eng: ✓
  └─ Categorization: ✓

  Data Retention: 100%
  After Transformation Score: 98%
  ██████████ EXCELLENT

Stage 4: ENRICHMENT
  Enrichers Applied: 3
  │
  ├─ Calculated Fields: +5 columns
  ├─ Categorization: +2 columns
  └─ Segmentation: +1 column

  After Enrichment Score: 98%
  ██████████ EXCELLENT

Stage 5: OUTPUT
  Export Formats: 3 (JSON, CSV, Parquet)
  │
  ├─ Records Exported: 100
  ├─ Format Integrity: ✓
  └─ File Sizes:
     • JSON: 85 KB
     • CSV: 62 KB
     • Parquet: 45 KB

  Final Quality Score: 98%
  ██████████ EXCELLENT
```

---

## Error Handling Flow

```
ERROR HANDLING & RECOVERY
═════════════════════════════════════════════════════════════════════════════

Try to Execute Stage
       │
       ▼
   Is Valid?  ──NO──→ Validation Error
       │             │
      YES            ├─ Log error
       │             ├─ Emit event: "validation_failed"
       ▼             ├─ Continue or exit based on config
   Execute Stage     └─ Return error in result
       │
       ├─ Exception?
       │     │
       │    YES ─→ Catch Exception
       │         │
       │         ├─ Log detailed error
       │         ├─ Emit event: "stage_failed"
       │         ├─ Add to error list
       │         ├─ Optional: Retry with backoff
       │         └─ Re-raise or continue
       │
       NO
       │
       ▼
   Success
       │
       ├─ Store metrics
       ├─ Emit event: "stage_completed"
       ├─ Pass data to next stage
       └─ Update cache


RESULT STRUCTURE ON ERROR
─────────────────────────────────────────────────────────────────────────────

result = {
    "pipeline_name": "DataProcessing",
    "start_time": "2024-06-12T10:30:00",
    "end_time": "2024-06-12T10:30:05",
    "stages": {
        "DataIngestion": {"records": 100, ...},
        "DataValidation": {"quality_score": 98, ...},
        # Stage that failed doesn't have complete metrics
    },
    "errors": [
        "DataTransformation failed: Column 'amount' not numeric"
    ],
    "total_events": 5
}
```

---

## Performance Characteristics

```
PIPELINE PERFORMANCE
═════════════════════════════════════════════════════════════════════════════

Dataset Size vs Processing Time:

Size (Records)      Time (seconds)    Memory Used       Throughput
10                  0.1               ~2 MB            100/sec
100                 0.5               ~10 MB           200/sec
1,000               2.3               ~50 MB           435/sec
10,000              18.5              ~400 MB          540/sec
100,000             165               ~3.5 GB          606/sec

Time Complexity Analysis:
├─ Ingestion: O(n)           - Linear scan
├─ Validation: O(n*m)        - n records, m columns
├─ Transformation: O(n*m*k)  - k transformations
├─ Enrichment: O(n*e)        - e enrichers
├─ Output: O(n*f)            - f output formats
└─ Total: O(n*m*(k+e+f))

Memory Usage:
├─ Input DF: ~1 KB per record
├─ Processing: ~2-3x input size
├─ Intermediate: ~1-2x per stage
└─ Output: ~1-2x input size

Optimization Strategies:
├─ Filter early (validation stage)
├─ Batch processing (1000 records per batch)
├─ Parquet format (10x smaller than JSON)
├─ Enable caching (avoid re-processing)
└─ Parallel transformations (future)
```

---

## Data Quality Matrix

```
QUALITY SCORE INTERPRETATION
═════════════════════════════════════════════════════════════════════════════

Score Range     Level       Icon    Interpretation
99-100%         EXCELLENT   ★★★★★  Production ready, minimal issues
90-98%          GOOD        ★★★★   Ready with minor attention
80-89%          ACCEPTABLE  ★★★    Usable but review recommended
<80%            POOR        ★★     Requires remediation before use


QUALITY ISSUES BY CATEGORY
─────────────────────────────────────────────────────────────────────────────

Issue Type                  Impact          Remediation
────────────────────────────────────────────────────────────────────────────
Null Values (>30%)          High (-20%)      Drop column or fill
Duplicates Found            Medium (-10%)    Remove duplicates
Type Mismatch               High (-15%)      Convert or validate
Missing Required Fields     High (-25%)      Data validation
Outliers Detected           Low (-5%)        Review/standardize
Format Inconsistency        Medium (-8%)     Normalize
```

This comprehensive visualization provides a complete picture of how data flows through the transformation pipeline, how quality is tracked, how errors are handled, and the performance characteristics of the system.
