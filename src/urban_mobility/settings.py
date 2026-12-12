"""Runtime settings read from environment variables.

The defaults match `compose.yaml` and are LOCAL DEVELOPMENT ONLY. They are well-known demo
credentials for a stack that listens on localhost; never reuse them anywhere else.
"""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Settings:
    # Object storage (RustFS, S3 compatible). Inside the compose network the host is `rustfs`.
    s3_endpoint: str = "http://rustfs:9000"
    s3_access_key: str = "rustfsadmin"  # local-only default
    s3_secret_key: str = "rustfsadmin"  # local-only default
    s3_region: str = "us-east-1"
    warehouse_bucket: str = "warehouse"

    # Iceberg REST catalog (Apache Polaris).
    polaris_uri: str = "http://polaris:8181/api/catalog"
    polaris_management_uri: str = "http://polaris:8181/api/management/v1"
    polaris_realm: str = "POLARIS"
    polaris_client_id: str = "root"  # local-only default
    polaris_client_secret: str = "s3cr3t"  # local-only default
    polaris_catalog: str = "lakehouse"

    # Bronze namespace written by dlt.
    bronze_schema: str = "bronze"

    cities_dir: Path = Path("cities")

    @property
    def catalog_base_prefix(self) -> str:
        """Polaris `default-base-location` is s3://<bucket>/<catalog name>."""
        return self.polaris_catalog

    @property
    def catalog_base_location(self) -> str:
        return f"s3://{self.warehouse_bucket}/{self.catalog_base_prefix}"

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> Settings:
        e = os.environ if env is None else env
        defaults = cls()

        def pick(name: str, default: str) -> str:
            return e.get(name, default)

        return cls(
            s3_endpoint=pick("S3_ENDPOINT", defaults.s3_endpoint),
            s3_access_key=pick("S3_ACCESS_KEY", defaults.s3_access_key),
            s3_secret_key=pick("S3_SECRET_KEY", defaults.s3_secret_key),
            s3_region=pick("S3_REGION", defaults.s3_region),
            warehouse_bucket=pick("WAREHOUSE_BUCKET", defaults.warehouse_bucket),
            polaris_uri=pick("POLARIS_URI", defaults.polaris_uri),
            polaris_management_uri=pick("POLARIS_MANAGEMENT_URI", defaults.polaris_management_uri),
            polaris_realm=pick("POLARIS_REALM", defaults.polaris_realm),
            polaris_client_id=pick("POLARIS_CLIENT_ID", defaults.polaris_client_id),
            polaris_client_secret=pick("POLARIS_CLIENT_SECRET", defaults.polaris_client_secret),
            polaris_catalog=pick("POLARIS_CATALOG", defaults.polaris_catalog),
            bronze_schema=pick("BRONZE_SCHEMA", defaults.bronze_schema),
            cities_dir=Path(pick("CITIES_DIR", str(defaults.cities_dir))),
        )
