"""One-shot, idempotent bootstrap of object storage and the Polaris catalog.

Mirrors the steps of Polaris' official Trino + RustFS guide (create the bucket, create a catalog
with S3 storage config, grant catalog_admin the manage-content privilege), written in Python so the
payloads can be unit tested and the script can be re-run safely.
"""

from __future__ import annotations

import logging
import time
from typing import Any

import boto3
import httpx
from botocore.client import Config
from botocore.exceptions import ClientError

from urban_mobility.settings import Settings

log = logging.getLogger(__name__)


def build_catalog_payload(settings: Settings) -> dict[str, Any]:
    """Body for POST /api/management/v1/catalogs. Endpoint and endpointInternal are both the
    in-network RustFS address because every client (Trino, dlt, dbt) runs inside the compose
    network; Polaris hands this endpoint back to clients in table configs."""
    return {
        "catalog": {
            "name": settings.polaris_catalog,
            "type": "INTERNAL",
            "readOnly": False,
            "properties": {"default-base-location": settings.catalog_base_location},
            "storageConfigInfo": {
                "storageType": "S3",
                "allowedLocations": [settings.catalog_base_location],
                "endpoint": settings.s3_endpoint,
                "endpointInternal": settings.s3_endpoint,
                "pathStyleAccess": True,
                "region": settings.s3_region,
            },
        }
    }


CATALOG_ADMIN_GRANT = {"type": "catalog", "privilege": "CATALOG_MANAGE_CONTENT"}


def s3_client(settings: Settings) -> Any:
    return boto3.client(
        "s3",
        endpoint_url=settings.s3_endpoint,
        aws_access_key_id=settings.s3_access_key,
        aws_secret_access_key=settings.s3_secret_key,
        region_name=settings.s3_region,
        config=Config(s3={"addressing_style": "path"}, retries={"max_attempts": 5}),
    )


def ensure_bucket(settings: Settings, client: Any | None = None) -> str:
    """Create the warehouse bucket if it is missing. Returns 'exists' or 'created'."""
    client = client or s3_client(settings)
    try:
        client.head_bucket(Bucket=settings.warehouse_bucket)
        return "exists"
    except ClientError as exc:
        code = str(exc.response.get("Error", {}).get("Code", ""))
        if code not in {"404", "NoSuchBucket", "NotFound"}:
            raise
    client.create_bucket(Bucket=settings.warehouse_bucket)
    return "created"


def polaris_token(settings: Settings, client: httpx.Client) -> str:
    response = client.post(
        f"{settings.polaris_uri}/v1/oauth/tokens",
        auth=(settings.polaris_client_id, settings.polaris_client_secret),
        headers={"Polaris-Realm": settings.polaris_realm},
        data={"grant_type": "client_credentials", "scope": "PRINCIPAL_ROLE:ALL"},
    )
    response.raise_for_status()
    token = response.json().get("access_token")
    if not token:
        raise RuntimeError("Polaris returned no access_token")
    return str(token)


def ensure_catalog(settings: Settings, client: httpx.Client, token: str) -> str:
    headers = {
        "Authorization": f"Bearer {token}",
        "Polaris-Realm": settings.polaris_realm,
        "Content-Type": "application/json",
    }
    base = settings.polaris_management_uri
    existing = client.get(f"{base}/catalogs/{settings.polaris_catalog}", headers=headers)
    if existing.status_code == 200:
        outcome = "exists"
    elif existing.status_code == 404:
        created = client.post(
            f"{base}/catalogs", headers=headers, json=build_catalog_payload(settings)
        )
        if created.status_code not in (200, 201):
            raise RuntimeError(f"catalog create failed: {created.status_code} {created.text}")
        outcome = "created"
    else:
        existing.raise_for_status()
        raise RuntimeError(f"unexpected status {existing.status_code}")
    grant = client.put(
        f"{base}/catalogs/{settings.polaris_catalog}/catalog-roles/catalog_admin/grants",
        headers=headers,
        json=CATALOG_ADMIN_GRANT,
    )
    if grant.status_code not in (200, 201, 204):
        raise RuntimeError(f"grant failed: {grant.status_code} {grant.text}")
    return outcome


def wait_for_polaris(settings: Settings, client: httpx.Client, attempts: int = 60) -> None:
    """Polaris' health endpoint is on the management port (8182) in the compose file, but token
    issuance is the real readiness signal for this script."""
    for attempt in range(1, attempts + 1):
        try:
            polaris_token(settings, client)
            return
        except (httpx.HTTPError, RuntimeError) as exc:
            log.info("waiting for Polaris (%d/%d): %s", attempt, attempts, exc)
            time.sleep(2)
    raise RuntimeError("Polaris did not become ready")


def run_bootstrap(settings: Settings) -> dict[str, str]:
    result = {"bucket": ensure_bucket(settings)}
    with httpx.Client(timeout=30.0) as client:
        wait_for_polaris(settings, client)
        token = polaris_token(settings, client)
        result["catalog"] = ensure_catalog(settings, client, token)
    return result
