import httpx
import pytest

from urban_mobility import bootstrap
from urban_mobility.settings import Settings

S = Settings()


def test_catalog_payload_matches_polaris_guide_shape():
    payload = bootstrap.build_catalog_payload(S)["catalog"]
    assert payload["name"] == "lakehouse"
    assert payload["type"] == "INTERNAL"
    assert payload["properties"]["default-base-location"] == "s3://warehouse/lakehouse"
    storage = payload["storageConfigInfo"]
    assert storage["storageType"] == "S3"
    assert storage["pathStyleAccess"] is True
    assert storage["allowedLocations"] == ["s3://warehouse/lakehouse"]
    assert storage["endpoint"] == storage["endpointInternal"] == "http://rustfs:9000"


def _client(handler):
    return httpx.Client(transport=httpx.MockTransport(handler))


def test_ensure_catalog_creates_when_missing_then_grants():
    calls = []

    def handler(request: httpx.Request) -> httpx.Response:
        calls.append((request.method, request.url.path))
        assert request.headers["Polaris-Realm"] == "POLARIS"
        if request.method == "GET":
            return httpx.Response(404)
        if request.method == "POST":
            return httpx.Response(201)
        return httpx.Response(204)

    with _client(handler) as client:
        assert bootstrap.ensure_catalog(S, client, "tok") == "created"
    assert calls[0] == ("GET", "/api/management/v1/catalogs/lakehouse")
    assert calls[1] == ("POST", "/api/management/v1/catalogs")
    assert calls[2][0] == "PUT" and calls[2][1].endswith("/catalog-roles/catalog_admin/grants")


def test_ensure_catalog_is_idempotent_when_present():
    methods = []

    def handler(request: httpx.Request) -> httpx.Response:
        methods.append(request.method)
        return httpx.Response(200 if request.method == "GET" else 204)

    with _client(handler) as client:
        assert bootstrap.ensure_catalog(S, client, "tok") == "exists"
    assert "POST" not in methods


def test_ensure_catalog_surfaces_create_errors():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(404 if request.method == "GET" else 400, text="bad")

    with _client(handler) as client, pytest.raises(RuntimeError, match="catalog create failed"):
        bootstrap.ensure_catalog(S, client, "tok")


def test_token_request_uses_basic_auth_and_realm():
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.headers["Authorization"].startswith("Basic ")
        assert request.headers["Polaris-Realm"] == "POLARIS"
        body = request.content.decode()
        assert "grant_type=client_credentials" in body
        assert "PRINCIPAL_ROLE%3AALL" in body
        return httpx.Response(200, json={"access_token": "abc"})

    with _client(handler) as client:
        assert bootstrap.polaris_token(S, client) == "abc"


class FakeS3:
    def __init__(self, exists: bool):
        self.exists = exists
        self.created: list[str] = []

    def head_bucket(self, Bucket):  # noqa: N803 (boto3 signature)
        if not self.exists:
            from botocore.exceptions import ClientError

            raise ClientError({"Error": {"Code": "404"}}, "HeadBucket")

    def create_bucket(self, Bucket):  # noqa: N803
        self.created.append(Bucket)


def test_ensure_bucket_creates_only_when_missing():
    missing, present = FakeS3(False), FakeS3(True)
    assert bootstrap.ensure_bucket(S, missing) == "created"
    assert missing.created == ["warehouse"]
    assert bootstrap.ensure_bucket(S, present) == "exists"
    assert present.created == []
