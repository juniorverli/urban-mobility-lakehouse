# Open Data Lakehouse

This repository contains a local Data Lakehouse architecture implementation using open-source components.

## Architecture Structure

* **catalog/**: Metadata management (Polaris Catalog).
* **engines/**: Compute layers separated by function.
  * \`query_engine/\`: Distributed SQL engine (Trino).
  * \`streaming_engine/\`: Real-time processing (Flink).
* **orchestration/**: Workflow management (e.g., Apache Airflow).
* **storage/**: Object storage layer (e.g., MinIO).
* **transform/**: Data transformation logic (dbt).

## Getting Started
*Work in progress.*
