# Transformation Pipeline - Quick Reference Guide

## Installation & Setup

### Prerequisites
- Python 3.8+
- pandas
- pydantic

### Import Required Modules
```python
from app.transformation_pipeline import (
    TransformationPipeline,
    DataIngestion,
    DataValidation,
    DataTransformation,
    DataEnrichment,
    DataOutput,
    create_standard_pipeline
)
```

---

## 5-Minute Quick Start

### Basic Pipeline (Copy & Paste)

```python
from app.transformation_pipeline import create_standard_pipeline
import json

# Step 1: Prepare your data
data = {
    "records": [
        {"id": 1, "name": "John Doe", "amount": 1000},
        {"id": 2, "name": "Jane Smith", "amount": 2500},
        {"id": 3, "name": "Bob Johnson", "amount": 1500},
    ],
    "source": "my_system"
}

# Step 2: Create pipeline
pipeline = create_standard_pipeline("MyFirstPipeline")

# Step 3: Execute
result = pipeline.execute(data, context={"output_dir": "./output"})

# Step 4: Inspect results
print(f"Records Processed: {result['stages']['DataIngestion']['records_processed']}")
print(f"Quality Score: {result['stages']['DataValidation']['quality_score']}%")
print(f"Output: {result['stages']['DataOutput']['outputs']}")

# Step 5: Get detailed report
report = pipeline.get_execution_report()
print(json.dumps(report["stage_metrics"], indent=2))
```

---

## Common Recipes

### Recipe 1: Process CSV File

```python
import pandas as pd
from app.transformation_pipeline import create_standard_pipeline

# Load CSV
df = pd.read_csv("data.csv")
records = df.to_dict('records')

# Create input
data = {"records": records, "source": "csv_import"}

# Process
pipeline = create_standard_pipeline("CSVProcessing")
result = pipeline.execute(data, context={"output_dir": "./output"})
```

### Recipe 2: Add Custom Transformation

```python
from app.transformation_pipeline import (
    TransformationPipeline,
    DataIngestion,
    DataValidation,
    DataTransformation,
    DataOutput
)

# Create pipeline
pipeline = TransformationPipeline("CustomPipeline")
pipeline.add_stage(DataIngestion())
pipeline.add_stage(DataValidation())

# Add transformation stage with custom logic
transformation = DataTransformation()

def convert_to_uppercase(df):
    for col in df.select_dtypes(include=['object']).columns:
        df[col] = df[col].str.upper()
    return df

transformation.add_transformation("uppercase", convert_to_uppercase)
pipeline.add_stage(transformation)
pipeline.add_stage(DataOutput())

# Execute
result = pipeline.execute(data)
```

### Recipe 3: Add Custom Enrichment

```python
from app.transformation_pipeline import DataEnrichment

enrichment = DataEnrichment()

def add_revenue_tier(df):
    if 'revenue' in df.columns:
        df['tier'] = pd.cut(
            df['revenue'],
            bins=[0, 1e6, 10e6, float('inf')],
            labels=['small', 'medium', 'large']
        )
    return df

enrichment.add_enricher("revenue_tier", add_revenue_tier)
```

### Recipe 4: Validate with Custom Rules

```python
from app.transformation_pipeline import DataValidation

validation = DataValidation(quality_threshold=85.0)

context = {
    "rules": {
        "email": "object",
        "amount": "float64",
        "date": "datetime64"
    }
}

result_df = validation.execute(df, context=context)
metrics = validation.validation_result
```

### Recipe 5: Output Multiple Formats

```python
from app.transformation_pipeline import DataOutput

output = DataOutput(output_formats=["json", "csv", "parquet"])

result = output.execute(
    df,
    context={"output_dir": "./exports"}
)

# Access outputs
json_file = result['outputs']['json']
csv_file = result['outputs']['csv']
parquet_file = result['outputs']['parquet']
```

---

## Debugging & Troubleshooting

### Check Pipeline Execution Report

```python
report = pipeline.get_execution_report()

# View all events
for event in report['events']:
    print(f"{event['timestamp']} - {event['event_type']}: {event['message']}")

# Check stage metrics
for stage, metrics in report['stage_metrics'].items():
    print(f"{stage}: {metrics}")
```

### Check Validation Results

```python
if validation.validation_result:
    result = validation.validation_result
    print(f"Valid: {result.is_valid}")
    print(f"Score: {result.quality_score}%")
    print(f"Errors: {result.errors}")
    print(f"Warnings: {result.warnings}")
```

### Enable Debug Logging

```python
import logging

logging.basicConfig(level=logging.DEBUG)
logger = logging.getLogger("app.transformation_pipeline")
logger.setLevel(logging.DEBUG)

# Now run pipeline with detailed logging
```

### Handle Pipeline Errors

```python
try:
    result = pipeline.execute(data)
except Exception as e:
    print(f"Pipeline Error: {str(e)}")
    # Access error details
    if result and 'errors' in result:
        for error in result['errors']:
            print(f"  - {error}")
```

---

## Component Reference

### DataIngestion

**Methods**:
- `execute(data: Dict, context: Dict) -> DataFrame`: Load and normalize data
- `validate_input(data: Dict) -> bool`: Check if input is valid
- `get_metrics() -> Dict`: Return ingestion metrics

**Input Format**:
```python
{
    "records": [
        {"col1": "val1", "col2": "val2"},
        ...
    ],
    "source": "source_name"  # optional
}
```

### DataValidation

**Methods**:
- `execute(df: DataFrame, context: Dict) -> DataFrame`: Validate data
- `validate_input(df: DataFrame) -> bool`: Check if input is DataFrame
- `get_metrics() -> Dict`: Return validation metrics

**Parameters**:
```python
validation = DataValidation(quality_threshold=80.0)
```

**Output Columns Added**:
- `_validation_passed`: Boolean flag

### DataTransformation

**Methods**:
- `add_transformation(name: str, func: Callable) -> None`: Register transformation
- `execute(df: DataFrame, context: Dict) -> DataFrame`: Apply transformations
- `validate_input(df: DataFrame) -> bool`: Check if input is DataFrame
- `get_metrics() -> Dict`: Return transformation metrics

### DataEnrichment

**Methods**:
- `add_enricher(name: str, func: Callable) -> None`: Register enricher
- `execute(df: DataFrame, context: Dict) -> DataFrame`: Apply enrichers
- `validate_input(df: DataFrame) -> bool`: Check if input is DataFrame
- `get_metrics() -> Dict`: Return enrichment metrics

**Output Columns Added**:
- `_enriched_at`: Enrichment timestamp

### DataOutput

**Methods**:
- `execute(df: DataFrame, context: Dict) -> Dict`: Export data
- `validate_input(df: DataFrame) -> bool`: Check if input is DataFrame
- `get_metrics() -> Dict`: Return output metrics

**Output Formats**:
- `json`: JSON Lines format
- `csv`: CSV format
- `parquet`: Apache Parquet format

---

## Performance Tips

### Tip 1: Use Parquet for Large Datasets
```python
# Parquet is 10-100x more efficient than JSON/CSV
output = DataOutput(output_formats=["parquet"])
```

### Tip 2: Filter Early
```python
# Filter at validation stage, not transformation
def filter_valid_records(df):
    return df[df['_validation_passed'] == True]
```

### Tip 3: Batch Large Datasets
```python
def process_in_batches(data, batch_size=1000):
    records = data['records']
    for i in range(0, len(records), batch_size):
        batch = records[i:i+batch_size]
        batch_data = {"records": batch, "source": data['source']}
        result = pipeline.execute(batch_data)
        yield result
```

### Tip 4: Cache Results
```python
pipeline = TransformationPipeline("Cached", enable_caching=True)
# Results are cached to avoid re-processing
```

---

## Real Examples

### Example 1: Invoice Processing

```python
from app.transformation_pipeline import (
    TransformationPipeline,
    DataIngestion,
    DataValidation,
    DataTransformation,
    DataEnrichment,
    DataOutput
)
import pandas as pd

# Setup
pipeline = TransformationPipeline("InvoiceProcessing")
pipeline.add_stage(DataIngestion())
pipeline.add_stage(DataValidation(quality_threshold=90.0))

# Transform
transformation = DataTransformation()

def calculate_totals(df):
    df['total_amount'] = df['amount'] + df['tax']
    return df

transformation.add_transformation("calculate_totals", calculate_totals)
pipeline.add_stage(transformation)

# Enrich
enrichment = DataEnrichment()

def categorize_invoice(df):
    df['invoice_category'] = pd.cut(
        df['amount'],
        bins=[0, 1000, 5000, float('inf')],
        labels=['small', 'medium', 'large']
    )
    return df

enrichment.add_enricher("categorize", categorize_invoice)
pipeline.add_stage(enrichment)

# Output
pipeline.add_stage(DataOutput(output_formats=["csv", "json"]))

# Execute
data = {"records": invoice_records, "source": "billing_system"}
result = pipeline.execute(data, context={"output_dir": "./invoices"})
```

### Example 2: Customer Deduplication

```python
# Create pipeline
pipeline = TransformationPipeline("CustomerDedupe")
pipeline.add_stage(DataIngestion())

# Validation with deduplication
validation = DataValidation(quality_threshold=80.0)
pipeline.add_stage(validation)

# Transform - remove duplicates
transformation = DataTransformation()

def deduplicate(df):
    return df.drop_duplicates(subset=['email']).reset_index(drop=True)

transformation.add_transformation("deduplicate", deduplicate)
pipeline.add_stage(transformation)

# Output
pipeline.add_stage(DataOutput(output_formats=["csv"]))

# Execute
result = pipeline.execute(customer_data)
print(f"Original: {len(customer_data['records'])}")
print(f"After dedup: {len(result['final_data'])}")
```

---

## API Reference

### TransformationPipeline

```python
class TransformationPipeline:
    def __init__(name: str, enable_caching: bool = False)
    def add_stage(stage: PipelineComponent) -> TransformationPipeline
    def execute(data: Any, context: Dict = None) -> Dict
    def emit_event(stage: str, event_type: str, message: str, metadata: Dict = None) -> None
    def get_execution_report() -> Dict
```

### Helper Functions

```python
def create_standard_pipeline(name: str = "StandardPipeline") -> TransformationPipeline
def normalize_whitespace(df: DataFrame) -> DataFrame
def standardize_datetime(df: DataFrame) -> DataFrame
def clean_numeric_fields(df: DataFrame) -> DataFrame
def add_calculated_fields(df: DataFrame) -> DataFrame
def add_categorization(df: DataFrame) -> DataFrame
```

---

## FAQ

**Q: Can I skip a stage?**
A: Yes, set `stage.is_enabled = False`

**Q: How do I handle large datasets?**
A: Process in batches or use Parquet format

**Q: Can I add my own transformations?**
A: Yes, use `add_transformation()` method

**Q: How do I track metrics?**
A: Use `get_execution_report()` for detailed metrics

**Q: Does it support parallelization?**
A: Stages are sequential, but transformations can be parallelized

**Q: How do I debug errors?**
A: Check `result['errors']` and enable debug logging

---

## See Also

- [Full Architecture Documentation](PIPELINE_ARCHITECTURE.md)
- [Example Scripts](app/pipeline_examples.py)
- [Pipeline Module](app/transformation_pipeline.py)
