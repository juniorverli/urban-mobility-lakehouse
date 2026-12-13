from dlt.common.libs import pyiceberg as dlt_pyiceberg

from urban_mobility import dlt_config
from urban_mobility.settings import Settings


def test_settings_defaults_and_env_override():
    s = Settings.from_env({"S3_ENDPOINT": "http://localhost:9000", "POLARIS_CATALOG": "x"})
    assert s.s3_endpoint == "http://localhost:9000"
    assert s.catalog_base_location == "s3://warehouse/x"
    assert Settings.from_env({}).catalog_base_location == "s3://warehouse/lakehouse"


def test_catalog_config_passes_dlts_own_validation():
    cfg = dlt_config.pyiceberg_rest_config(Settings())
    dlt_pyiceberg.PyicebergCatalogConfig(**cfg)
    assert cfg["type"] == "rest"
    assert cfg["warehouse"] == "lakehouse"
    assert cfg["uri"].endswith("/api/catalog")
    assert cfg["header.Polaris-Realm"] == "POLARIS"
    assert "vended" not in " ".join(cfg)


def test_dlt_resolves_the_injected_catalog_section(monkeypatch):
    """get_catalog() must hand our dict to pyiceberg's loader; no network is touched."""
    captured = {}

    def fake_load(name, config):
        captured["name"], captured["config"] = name, config
        return object()

    monkeypatch.setattr(dlt_pyiceberg, "_load_catalog_from_config", fake_load)
    dlt_config.apply_catalog_config(Settings())
    dlt_pyiceberg.get_catalog()
    assert captured["name"] == "lakehouse"
    assert captured["config"]["uri"] == "http://polaris:8181/api/catalog"
    assert captured["config"]["s3.endpoint"] == "http://rustfs:9000"


def test_filesystem_destination_points_at_the_catalog_base_location():
    destination = dlt_config.filesystem_destination(Settings())
    assert destination.config_params["bucket_url"] == "s3://warehouse/lakehouse"
