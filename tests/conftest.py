import json
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"


@pytest.fixture
def fixtures() -> Path:
    return FIXTURES


@pytest.fixture
def load_json():
    def _load(name: str):
        return json.loads((FIXTURES / name).read_text(encoding="utf-8"))

    return _load


@pytest.fixture
def cities_dir() -> Path:
    return ROOT / "cities"


@pytest.fixture(autouse=True)
def _reset_dlt_catalog_config():
    """`apply_catalog_config` writes into dlt's process-wide config; undo it after every test so a
    later test cannot silently inherit a Polaris catalog."""
    yield
    import dlt

    dlt.secrets["iceberg_catalog.iceberg_catalog_config"] = None
    dlt.config["iceberg_catalog.iceberg_catalog_name"] = "default"
    dlt.config["iceberg_catalog.iceberg_catalog_type"] = "sql"
