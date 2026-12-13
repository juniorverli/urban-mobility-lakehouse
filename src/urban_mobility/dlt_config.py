"""dlt destination and Iceberg REST catalog configuration, built from `Settings`.

dlt's `filesystem` destination with `table_format="iceberg"` writes through pyiceberg into the
catalog named in the `iceberg_catalog` config section. We point that at Polaris. The bucket URL is
the catalog's base location, so table locations (`<bucket_url>/<dataset>/<table>`) fall inside the
namespace directory that Polaris assigns.

Storage access uses static RustFS credentials rather than vended ones: RustFS has no STS, and a
static key keeps the ingest path independent of Polaris' credential vending.
"""

from __future__ import annotations

from typing import Any

import dlt
from dlt.common.configuration.specs import AwsCredentials

from urban_mobility.settings import Settings

CATALOG_NAME = "lakehouse"


def pyiceberg_rest_config(settings: Settings) -> dict[str, Any]:
    """Keyword properties handed to `pyiceberg.catalog.load_catalog` for the Polaris REST API."""
    return {
        "type": "rest",
        "uri": settings.polaris_uri,
        "warehouse": settings.polaris_catalog,
        "credential": f"{settings.polaris_client_id}:{settings.polaris_client_secret}",
        "scope": "PRINCIPAL_ROLE:ALL",
        "header.Polaris-Realm": settings.polaris_realm,
        "py-io-impl": "pyiceberg.io.fsspec.FsspecFileIO",
        "s3.endpoint": settings.s3_endpoint,
        "s3.access-key-id": settings.s3_access_key,
        "s3.secret-access-key": settings.s3_secret_key,
        "s3.region": settings.s3_region,
        "s3.path-style-access": "true",
    }


def apply_catalog_config(settings: Settings) -> None:
    """Inject the catalog section into dlt's in-memory config providers."""
    dlt.config["iceberg_catalog.iceberg_catalog_name"] = CATALOG_NAME
    dlt.config["iceberg_catalog.iceberg_catalog_type"] = "rest"
    dlt.secrets["iceberg_catalog.iceberg_catalog_config"] = pyiceberg_rest_config(settings)


def filesystem_destination(settings: Settings) -> Any:
    credentials = AwsCredentials(
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        endpoint_url=settings.s3_endpoint,
        region_name=settings.s3_region,
    )
    return dlt.destinations.filesystem(
        bucket_url=settings.catalog_base_location,
        credentials=credentials,
        iceberg_table_properties={
            "write.format.default": "parquet",
            "write.parquet.compression-codec": "zstd",
        },
    )
