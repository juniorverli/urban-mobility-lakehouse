"""Static checks of compose.yaml and friends. No container runtime involved."""

import re
from pathlib import Path

import pytest
import yaml

ROOT = Path(__file__).resolve().parent.parent
COMPOSE = yaml.safe_load((ROOT / "compose.yaml").read_text())
SERVICES = COMPOSE["services"]
ONE_SHOT = {"polaris-bootstrap", "lakehouse-init", "superset-init", "ingest", "dbt"}


def test_third_party_images_are_pinned_to_exact_versions():
    for name, service in SERVICES.items():
        image = service["image"]
        if image.startswith("urban-mobility-lakehouse/"):
            continue
        tag = image.split(":")[-1]
        assert ":" in image and tag != "latest", f"{name} uses an unpinned image: {image}"
        assert re.match(r"^\d+(\.\d+)*$", tag), f"{name}: tag {tag} is not a plain version"


def test_required_versions_from_the_brief():
    assert SERVICES["rustfs"]["image"] == "rustfs/rustfs:1.0.7"
    assert SERVICES["polaris"]["image"].startswith("apache/polaris:1.")
    assert SERVICES["superset"]["build"]["context"] == "docker/superset"
    assert "apache/superset:6.1.0" in (ROOT / "docker/superset/Dockerfile").read_text()


def test_ports_bind_to_loopback_only():
    for name, service in SERVICES.items():
        for port in service.get("ports", []):
            assert str(port).startswith("127.0.0.1:"), f"{name} publishes {port} publicly"


def test_every_service_has_a_memory_limit():
    for name, service in SERVICES.items():
        assert "mem_limit" in service, f"{name} has no mem_limit"


def test_long_running_services_have_healthchecks():
    for name, service in SERVICES.items():
        if name in ONE_SHOT or service.get("restart") == "unless-stopped":
            continue
        assert "healthcheck" in service, f"{name} has no healthcheck"


def test_depends_on_targets_exist_and_one_shots_wait_for_completion():
    for name, service in SERVICES.items():
        for dep, condition in service.get("depends_on", {}).items():
            assert dep in SERVICES, f"{name} depends on unknown {dep}"
            if dep in {"polaris-bootstrap", "lakehouse-init", "superset-init"}:
                assert condition["condition"] == "service_completed_successfully"
            else:
                assert condition["condition"] == "service_healthy"


def test_default_credentials_are_marked_local_only():
    text = (ROOT / "compose.yaml").read_text()
    assert "LOCAL DEVELOPMENT ONLY" in text
    for line in text.splitlines():
        if re.search(r"(PASSWORD|SECRET|ACCESS_KEY)\S*:\s*\$\{", line):
            assert "LOCAL ONLY" in line or "SUPERSET_SECRET_KEY" in line, line


def test_mounted_files_exist():
    for service in SERVICES.values():
        for volume in service.get("volumes", []):
            if isinstance(volume, str) and volume.startswith("./"):
                host = volume.split(":")[0]
                if host.startswith("./dbt/target"):
                    continue
                assert (ROOT / host).exists(), f"missing mount source {host}"


def test_trino_rules_are_valid_json_and_bi_reader_is_read_only():
    import json

    rules = json.loads((ROOT / "trino/etc/rules.json").read_text())
    bi_catalog = [r for r in rules["catalogs"] if r.get("user") == "bi_reader"]
    assert bi_catalog and all(r["allow"] == "read-only" for r in bi_catalog)
    bi_tables = [r for r in rules["tables"] if r.get("user") == "bi_reader"]
    assert bi_tables and all(r["privileges"] == ["SELECT"] for r in bi_tables)
    assert all(r.get("schema") == "marts" for r in bi_tables)


def test_no_secrets_are_committed():
    suspicious = re.compile(r"(?i)(api[_-]?key|token)\s*[:=]\s*['\"]?[A-Za-z0-9+/_-]{24,}")
    for path in ROOT.rglob("*"):
        if (
            path.is_file()
            and ".venv" not in path.parts
            and ".git" not in path.parts
            and path.suffix
            in {".yaml", ".yml", ".py", ".md", ".json", ".properties", ".toml", ".example"}
            and path.name != "uv.lock"
        ):
            assert not suspicious.search(path.read_text(errors="ignore")), path


@pytest.mark.parametrize("name", [".env.example", ".mcp.json.example"])
def test_example_files_present(name):
    assert (ROOT / name).exists()
