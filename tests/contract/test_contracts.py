"""Contract gate (build plan phase 0): contracts are valid and code generated from them is current."""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import yaml
from openapi_spec_validator import validate

ROOT = Path(__file__).resolve().parents[2]
OPENAPI = ROOT / "docs/04-api/openapi.yaml"
GENERATED = ROOT / "packages/sopi-core/src/sopi_core/contracts/openapi_models.py"
SCHEMA = ROOT / "docs/03-data/schema.sql"
BASELINE = ROOT / "services/admin-api/migrations/versions/0001_baseline.sql"
COMPOSE = ROOT / "deploy/compose/docker-compose.yml"
FOREIGN = {5001, 5432, 5678, 6333, 8080, 11434}


def test_openapi_is_valid() -> None:
    validate(yaml.safe_load(OPENAPI.read_text(encoding="utf-8")))


def test_generated_models_match_openapi() -> None:
    """TC-API-001 prerequisite: sopi_core.contracts is regenerated whenever openapi.yaml changes."""
    # Generate inside the repo so ruff-format picks up the same pyproject settings as `tasks.py gen`.
    out = ROOT / ".pytest_cache" / "openapi_models_check.py"
    out.parent.mkdir(exist_ok=True)
    exe = Path(sys.executable).with_name("datamodel-codegen.exe" if os.name == "nt" else "datamodel-codegen")
    cmd = [
        str(exe),
        "--input",
        str(OPENAPI),
        "--input-file-type",
        "openapi",
        "--output",
        str(out),
        "--output-model-type",
        "pydantic_v2.BaseModel",
        "--target-python-version",
        "3.12",
        "--use-annotated",
        "--use-standard-collections",
        "--use-union-operator",
        "--field-constraints",
        "--disable-timestamp",
        "--use-schema-description",
        "--formatters",
        "ruff-format",
    ]
    subprocess.run(cmd, check=True, capture_output=True)  # noqa: S603
    norm = lambda s: re.sub(r"#\s+filename:.*\n", "", s)  # noqa: E731
    assert norm(out.read_text(encoding="utf-8")) == norm(GENERATED.read_text(encoding="utf-8")), (
        "openapi.yaml changed: run `python tasks.py gen` and commit the result"
    )


def test_generated_models_import() -> None:
    from sopi_core.contracts import openapi_models as m

    req = m.ChatCompletionRequest(model="auto", messages=[{"role": "user", "content": "hi"}])
    assert req.model == "auto"


def test_migration_baseline_matches_schema_sql() -> None:
    """TC-DAT-001 (static half): the Alembic baseline is exactly the reference DDL."""
    assert BASELINE.read_bytes().replace(b"\r\n", b"\n") == SCHEMA.read_bytes().replace(b"\r\n", b"\n"), (
        "schema.sql changed: add a new Alembic revision (the baseline is frozen) and update this check"
    )


def test_compose_ports_are_loopback_and_clear_of_other_projects() -> None:
    compose = yaml.safe_load(COMPOSE.read_text(encoding="utf-8"))
    for name, svc in compose["services"].items():
        for mapping in svc.get("ports", []):
            host_ip, host_port, _ = str(mapping).split(":")
            assert host_ip == "127.0.0.1", f"{name} publishes on {host_ip} (security spec §10)"
            assert 18000 <= int(host_port) <= 18999 and int(host_port) not in FOREIGN, f"{name}:{host_port}"


def test_traceability_has_no_gaps() -> None:
    r = subprocess.run([sys.executable, str(ROOT / "tools/traceability.py"), "--check"], capture_output=True, text=True)  # noqa: S603
    assert r.returncode == 0, r.stdout
