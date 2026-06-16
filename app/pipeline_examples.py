"""
Sample Data and Usage Examples for Transformation Pipeline

Demonstrates practical usage of the transformation pipeline with realistic data.
"""

from datetime import datetime, timedelta
from typing import List, Dict, Any
import pandas as pd
import json


# ============================================================================
# SAMPLE DATA GENERATORS
# ============================================================================

class SampleDataGenerator:
    """Generate realistic sample data for pipeline testing."""

    @staticmethod
    def generate_invoice_data(record_count: int = 100) -> List[Dict[str, Any]]:
        """
        Generate sample invoice data.

        Returns:
            List of invoice records
        """
        records = []
        statuses = ["pending", "completed", "failed", "processing"]
        categories = ["consulting", "software", "support", "training"]

        for i in range(record_count):
            date = datetime.utcnow() - timedelta(days=i % 30)
            records.append({
                "invoice_id": f"INV-{1000 + i:04d}",
                "customer_name": f"Customer {i % 20 + 1}",
                "email": f"customer{i % 20 + 1}@example.com",
                "amount": round(100 + (i * 50) % 5000, 2),
                "currency": "USD",
                "date": date.isoformat(),
                "due_date": (date + timedelta(days=30)).isoformat(),
                "status": statuses[i % len(statuses)],
                "category": categories[i % len(categories)],
                "tax": round((100 + (i * 50) % 5000) * 0.10, 2),
                "description": f"  Service Delivery {i}  ",  # Whitespace to normalize
                "payment_method": "credit_card" if i % 2 == 0 else "bank_transfer",
                "notes": f"Invoice for {categories[i % len(categories)]} services",
            })

        return records

    @staticmethod
    def generate_customer_data(record_count: int = 50) -> List[Dict[str, Any]]:
        """
        Generate sample customer data.

        Returns:
            List of customer records
        """
        records = []
        industries = ["Technology", "Finance", "Healthcare", "Retail"]
        regions = ["North America", "Europe", "Asia", "South America"]

        for i in range(record_count):
            records.append({
                "customer_id": f"CUST-{5000 + i:05d}",
                "name": f"Company {i + 1}",
                "industry": industries[i % len(industries)],
                "region": regions[i % len(regions)],
                "established_year": 2000 + (i % 23),
                "revenue": round(1000000 + (i * 100000) % 50000000, 2),
                "employees": 50 + (i * 10) % 5000,
                "contact_email": f"contact@company{i+1}.com",
                "website": f"https://company{i+1}.com",
                "created_date": (datetime.utcnow() - timedelta(days=i)).isoformat(),
                "status": "active" if i % 10 != 0 else "inactive",
            })

        return records

    @staticmethod
    def generate_transaction_data(record_count: int = 200) -> List[Dict[str, Any]]:
        """
        Generate sample transaction data.

        Returns:
            List of transaction records
        """
        records = []
        transaction_types = ["purchase", "refund", "transfer", "payment"]

        for i in range(record_count):
            date = datetime.utcnow() - timedelta(hours=i % 720)
            records.append({
                "transaction_id": f"TXN-{10000 + i:06d}",
                "account_id": f"ACC-{1000 + (i % 30):04d}",
                "amount": round(10 + (i * 75) % 10000, 2),
                "type": transaction_types[i % len(transaction_types)],
                "timestamp": date.isoformat(),
                "status": "completed" if i % 20 != 0 else "pending",
                "merchant": f"Merchant {i % 100 + 1}",
                "description": f"Transaction for goods and services ",  # Extra spaces
                "fee": round((10 + (i * 75) % 10000) * 0.02, 2),
                "balance_after": round(10000 + (i * 100) % 50000, 2),
                "reference": f"REF{i:08d}",
            })

        return records


# ============================================================================
# SAMPLE DATA INSTANCES
# ============================================================================

SAMPLE_INVOICE_DATA = SampleDataGenerator.generate_invoice_data(100)
SAMPLE_CUSTOMER_DATA = SampleDataGenerator.generate_customer_data(50)
SAMPLE_TRANSACTION_DATA = SampleDataGenerator.generate_transaction_data(200)


# ============================================================================
# EXAMPLE USAGE SCENARIOS
# ============================================================================

def example_1_basic_pipeline():
    """
    Example 1: Basic pipeline execution with invoice data.
    Demonstrates full pipeline execution from ingestion to output.
    """
    from app.transformation_pipeline import (
        TransformationPipeline,
        DataIngestion,
        DataValidation,
        DataTransformation,
        DataEnrichment,
        DataOutput,
        normalize_whitespace,
        add_calculated_fields,
    )

    print("=" * 80)
    print("EXAMPLE 1: Basic Pipeline Execution")
    print("=" * 80)

    # Create pipeline
    pipeline = TransformationPipeline("InvoiceProcessing")

    # Add stages
    pipeline.add_stage(DataIngestion())
    pipeline.add_stage(DataValidation(quality_threshold=85.0))

    transformation = DataTransformation()
    transformation.add_transformation("normalize_whitespace", normalize_whitespace)
    transformation.add_transformation("calculate_totals", lambda df: df)
    pipeline.add_stage(transformation)

    enrichment = DataEnrichment()
    enrichment.add_enricher("add_calculated_fields", add_calculated_fields)
    pipeline.add_stage(enrichment)

    pipeline.add_stage(DataOutput())

    # Prepare input data
    input_data = {
        "records": SAMPLE_INVOICE_DATA[:10],  # Use first 10 records
        "source": "invoice_system"
    }

    # Execute pipeline
    result = pipeline.execute(input_data, context={"output_dir": "./output/example1"})

    print("\n✓ Pipeline Execution Successful")
    print(f"  - Records processed: {result['stages']['DataIngestion']['records_processed']}")
    print(f"  - Data quality: {result['stages']['DataValidation']['quality_score']:.1f}%")

    # Print report
    report = pipeline.get_execution_report()
    print("\nPipeline Report:")
    print(json.dumps(report["stage_metrics"], indent=2))


def example_2_customer_data_pipeline():
    """
    Example 2: Customer data processing pipeline with validation.
    Demonstrates validation and data quality monitoring.
    """
    from app.transformation_pipeline import (
        TransformationPipeline,
        DataIngestion,
        DataValidation,
        DataTransformation,
        DataEnrichment,
        DataOutput,
        normalize_whitespace,
        add_categorization,
    )

    print("\n" + "=" * 80)
    print("EXAMPLE 2: Customer Data Pipeline with Quality Monitoring")
    print("=" * 80)

    # Create specialized pipeline
    pipeline = TransformationPipeline("CustomerDataProcessing")

    # Ingestion
    pipeline.add_stage(DataIngestion())

    # Validation with custom rules
    validation = DataValidation(quality_threshold=90.0)
    pipeline.add_stage(validation)

    # Transformation
    transformation = DataTransformation()
    transformation.add_transformation("normalize_whitespace", normalize_whitespace)
    pipeline.add_stage(transformation)

    # Enrichment with business logic
    enrichment = DataEnrichment()
    enrichment.add_enricher("add_categorization", add_categorization)

    def add_segment_info(df):
        """Add customer segment based on revenue."""
        if 'revenue' in df.columns:
            df['segment'] = pd.cut(
                df['revenue'],
                bins=[0, 1e6, 10e6, float('inf')],
                labels=['small', 'medium', 'enterprise']
            )
        return df

    enrichment.add_enricher("add_segment_info", add_segment_info)
    pipeline.add_stage(enrichment)

    # Output
    pipeline.add_stage(DataOutput(output_formats=["json", "csv"]))

    # Execute
    input_data = {
        "records": SAMPLE_CUSTOMER_DATA,
        "source": "crm_system"
    }

    result = pipeline.execute(input_data, context={"output_dir": "./output/example2"})

    print("\n✓ Customer Pipeline Execution Successful")
    print(f"  - Records processed: {result['stages']['DataIngestion']['records_processed']}")

    # Display validation metrics
    validation_metrics = result['stages']['DataValidation']
    print(f"\nData Quality Metrics:")
    print(f"  - Quality Score: {validation_metrics['quality_score']:.1f}%")
    print(f"  - Quality Level: {validation_metrics['quality_level']}")
    print(f"  - Valid Records: {validation_metrics['valid_records']}/{validation_metrics['total_records']}")


def example_3_transaction_pipeline():
    """
    Example 3: High-volume transaction processing.
    Demonstrates handling large datasets with transformation metrics.
    """
    from app.transformation_pipeline import (
        TransformationPipeline,
        DataIngestion,
        DataValidation,
        DataTransformation,
        DataEnrichment,
        DataOutput,
        normalize_whitespace,
        clean_numeric_fields,
    )

    print("\n" + "=" * 80)
    print("EXAMPLE 3: High-Volume Transaction Processing")
    print("=" * 80)

    pipeline = TransformationPipeline("TransactionProcessing")

    # Ingestion
    pipeline.add_stage(DataIngestion())

    # Validation
    pipeline.add_stage(DataValidation(quality_threshold=95.0))

    # Transformation with numeric cleaning
    transformation = DataTransformation()
    transformation.add_transformation("normalize_whitespace", normalize_whitespace)
    transformation.add_transformation("clean_numeric_fields", clean_numeric_fields)

    def enrich_merchant_data(df):
        """Enrich with merchant category."""
        if 'merchant' in df.columns:
            merchants = df['merchant'].str.extract(r'(\d+)', expand=False).astype(int)
            df['merchant_category'] = merchants % 5  # Categorize merchants
        return df

    transformation.add_transformation("enrich_merchant_data", enrich_merchant_data)
    pipeline.add_stage(transformation)

    # Enrichment
    enrichment = DataEnrichment()

    def add_risk_score(df):
        """Add fraud risk score."""
        if 'amount' in df.columns and 'fee' in df.columns:
            df['risk_score'] = ((df['amount'] * 0.1) + (df['fee'] * 10)).round(2)
        return df

    enrichment.add_enricher("add_risk_score", add_risk_score)
    pipeline.add_stage(enrichment)

    # Output
    pipeline.add_stage(DataOutput(output_formats=["parquet", "json"]))

    # Execute
    input_data = {
        "records": SAMPLE_TRANSACTION_DATA,
        "source": "payment_gateway"
    }

    result = pipeline.execute(input_data, context={"output_dir": "./output/example3"})

    print("\n✓ Transaction Pipeline Execution Successful")

    # Display transformation metrics
    transformation_metrics = result['stages']['DataTransformation']
    print(f"\nTransformation Metrics:")
    print(f"  - Input Records: {transformation_metrics['input_records']}")
    print(f"  - Output Records: {transformation_metrics['output_records']}")
    print(f"  - Retention Rate: {transformation_metrics.get('get_retention_rate', 100)}%")
    print(f"  - Transformations Applied: {transformation_metrics['transformations_applied']}")


def example_4_custom_validation():
    """
    Example 4: Custom validation rules.
    Demonstrates how to apply domain-specific validation logic.
    """
    from app.transformation_pipeline import (
        TransformationPipeline,
        DataIngestion,
        DataValidation,
    )

    print("\n" + "=" * 80)
    print("EXAMPLE 4: Custom Validation Rules")
    print("=" * 80)

    # Create pipeline with custom validation
    pipeline = TransformationPipeline("CustomValidationExample")

    # Ingestion
    pipeline.add_stage(DataIngestion())

    # Validation with data type rules
    validation = DataValidation(quality_threshold=80.0)
    pipeline.add_stage(validation)

    # Prepare data with type requirements
    input_data = {
        "records": SAMPLE_INVOICE_DATA[:5],
        "source": "finance_system"
    }

    context = {
        "rules": {
            "amount": "float64",
            "tax": "float64",
        }
    }

    result = pipeline.execute(input_data, context=context)

    print("\n✓ Custom Validation Completed")
    validation_metrics = result['stages']['DataValidation']
    print(f"  - Quality Score: {validation_metrics['quality_score']:.1f}%")
    print(f"  - Warnings: {len(validation_metrics['warnings'])}")
    print(f"  - Errors: {len(validation_metrics['errors'])}")


def example_5_pipeline_comparison():
    """
    Example 5: Compare pipeline performance across different datasets.
    Demonstrates monitoring and comparing pipeline metrics.
    """
    from app.transformation_pipeline import create_standard_pipeline

    print("\n" + "=" * 80)
    print("EXAMPLE 5: Pipeline Comparison Across Datasets")
    print("=" * 80)

    datasets = [
        ("Invoice Data", SAMPLE_INVOICE_DATA),
        ("Customer Data", SAMPLE_CUSTOMER_DATA),
        ("Transaction Data", SAMPLE_TRANSACTION_DATA),
    ]

    comparison_results = []

    for name, data in datasets:
        pipeline = create_standard_pipeline(name)

        input_data = {"records": data, "source": name.lower()}

        result = pipeline.execute(
            input_data,
            context={"output_dir": f"./output/{name.lower()}"}
        )

        comparison_results.append({
            "dataset": name,
            "records": result['stages']['DataIngestion']['records_processed'],
            "quality": result['stages']['DataValidation']['quality_score'],
            "quality_level": result['stages']['DataValidation']['quality_level'],
        })

    print("\nPipeline Performance Comparison:")
    print("-" * 80)
    print(f"{'Dataset':<20} {'Records':<15} {'Quality':<15} {'Level':<15}")
    print("-" * 80)

    for result in comparison_results:
        print(
            f"{result['dataset']:<20} {result['records']:<15} "
            f"{result['quality']:.1f}%{'':<8} {result['quality_level']:<15}"
        )


# ============================================================================
# ARCHITECTURE VISUALIZATION (TEXT-BASED)
# ============================================================================

ARCHITECTURE_DIAGRAM = """
╔════════════════════════════════════════════════════════════════════════════╗
║                  TRANSFORMATION PIPELINE ARCHITECTURE                       ║
╚════════════════════════════════════════════════════════════════════════════╝

                              INPUT DATA
                                  │
                                  ▼
        ┌─────────────────────────────────────────────────────┐
        │         STAGE 1: DATA INGESTION                     │
        ├─────────────────────────────────────────────────────┤
        │ • Load from multiple sources (PDF, CSV, JSON, DB)   │
        │ • Normalize to DataFrame                            │
        │ • Add metadata (_ingestion_timestamp, _source)      │
        │ • Generate unique record IDs                        │
        └─────────────────────────────────────────────────────┘
                                  │
                                  ▼
        ┌─────────────────────────────────────────────────────┐
        │         STAGE 2: DATA VALIDATION                    │
        ├─────────────────────────────────────────────────────┤
        │ • Check null values & data types                    │
        │ • Detect & remove duplicates                        │
        │ • Calculate quality score (0-100%)                  │
        │ • Generate validation report                        │
        │ • Quality Levels:                                   │
        │   - Excellent (99-100%)                             │
        │   - Good (90-98%)                                   │
        │   - Acceptable (80-89%)                             │
        │   - Poor (<80%)                                     │
        └─────────────────────────────────────────────────────┘
                                  │
                                  ▼
        ┌─────────────────────────────────────────────────────┐
        │         STAGE 3: TRANSFORMATION                     │
        ├─────────────────────────────────────────────────────┤
        │ Pluggable Transformations:                          │
        │ • Normalize whitespace                              │
        │ • Standardize datetime formats                      │
        │ • Clean numeric fields                              │
        │ • Custom domain logic                               │
        │ • Feature engineering                               │
        │ Metrics Tracked:                                    │
        │ • Input/Output record counts                        │
        │ • Fields added/removed                              │
        │ • Retention rate                                    │
        └─────────────────────────────────────────────────────┘
                                  │
                                  ▼
        ┌─────────────────────────────────────────────────────┐
        │         STAGE 4: DATA ENRICHMENT                    │
        ├─────────────────────────────────────────────────────┤
        │ Pluggable Enrichers:                                │
        │ • Add calculated fields                             │
        │ • Categorization logic                              │
        │ • External data lookups                             │
        │ • AI/ML model predictions                           │
        │ • Domain-specific enrichment                        │
        │ Output:                                             │
        │ • Enhanced DataFrame with new columns               │
        │ • _enriched_at timestamp                            │
        └─────────────────────────────────────────────────────┘
                                  │
                                  ▼
        ┌─────────────────────────────────────────────────────┐
        │         STAGE 5: DATA OUTPUT                        │
        ├─────────────────────────────────────────────────────┤
        │ Multiple Format Export:                             │
        │ • JSON (human-readable)                             │
        │ • CSV (spreadsheet compatible)                      │
        │ • Parquet (efficient storage)                       │
        │ • Database insertion                                │
        │ • API publishing                                    │
        └─────────────────────────────────────────────────────┘
                                  │
                                  ▼
                              OUTPUT DATA
                        (Processed & Enriched)

═════════════════════════════════════════════════════════════════════════════

COMPONENT INTERACTION DIAGRAM:

    ┌──────────────────┐
    │ Input Data Pool  │
    └────────┬─────────┘
             │
    ┌────────▼────────────────────┐
    │ TransformationPipeline      │
    │ ├─ Orchestration            │
    │ ├─ Event Management         │
    │ ├─ Error Handling           │
    │ ├─ Caching Support          │
    │ └─ Report Generation        │
    └────────┬─────────────────────┘
             │
    ┌────────┴────────────────────┐
    │   Pipeline Components       │
    │                             │
    │  ┌─────────────────────┐    │
    │  │ DataIngestion       │    │
    │  │ ├─ validate_input() │    │
    │  │ ├─ execute()        │    │
    │  │ └─ get_metrics()    │    │
    │  └─────────────────────┘    │
    │           ▼                 │
    │  ┌─────────────────────┐    │
    │  │ DataValidation      │    │
    │  │ ├─ validate_input() │    │
    │  │ ├─ execute()        │    │
    │  │ └─ get_metrics()    │    │
    │  └─────────────────────┘    │
    │           ▼                 │
    │  ┌─────────────────────┐    │
    │  │ DataTransformation  │    │
    │  │ ├─ add_trans()      │    │
    │  │ ├─ execute()        │    │
    │  │ └─ get_metrics()    │    │
    │  └─────────────────────┘    │
    │           ▼                 │
    │  ┌─────────────────────┐    │
    │  │ DataEnrichment      │    │
    │  │ ├─ add_enricher()   │    │
    │  │ ├─ execute()        │    │
    │  │ └─ get_metrics()    │    │
    │  └─────────────────────┘    │
    │           ▼                 │
    │  ┌─────────────────────┐    │
    │  │ DataOutput          │    │
    │  │ ├─ validate_input() │    │
    │  │ ├─ execute()        │    │
    │  │ └─ get_metrics()    │    │
    │  └─────────────────────┘    │
    │                             │
    └────────┬─────────────────────┘
             │
    ┌────────▼─────────────────────┐
    │ Execution Report             │
    │ ├─ Metrics per stage         │
    │ ├─ Events log                │
    │ ├─ Error tracking            │
    │ └─ Performance stats         │
    └──────────────────────────────┘

"""


# ============================================================================
# MAIN EXECUTION
# ============================================================================

if __name__ == "__main__":
    print(ARCHITECTURE_DIAGRAM)

    # Run all examples
    example_1_basic_pipeline()
    example_2_customer_data_pipeline()
    example_3_transaction_pipeline()
    example_4_custom_validation()
    example_5_pipeline_comparison()

    print("\n" + "=" * 80)
    print("All examples completed successfully!")
    print("=" * 80)
