"""Unit tests for the stdlib CycloneDX SBOM generator."""

from __future__ import annotations

import json
from pathlib import Path

from travelos import __version__
from travelos.sbom import build_sbom, license_inventory
from travelos.sbom import main as sbom_main


def test_sbom_is_deterministic_cyclonedx_and_declares_mit() -> None:
    first = build_sbom()
    assert first == build_sbom()
    assert first["bomFormat"] == "CycloneDX"
    assert first["specVersion"] == "1.5"
    assert first["version"] == 1
    assert first["serialNumber"].startswith("urn:uuid:")
    root = first["metadata"]["component"]
    assert root["name"] == "travelos"
    assert root["version"] == __version__
    assert root["licenses"] == [{"expression": "MIT"}]
    assert root["purl"] == f"pkg:pypi/travelos@{__version__}"
    purls = {component["purl"] for component in first["components"]}
    assert f"pkg:pypi/travelos@{__version__}" not in purls
    assert all(component["type"] == "library" for component in first["components"])
    assert all("version" in component for component in first["components"])
    # No licence is invented for components whose licence is not declared.
    assert all(
        component.get("licenses") == [{"license": {"name": "NOASSERTION"}}]
        or all("expression" in item or "license" in item for item in component.get("licenses", []))
        for component in first["components"]
    )


def test_license_inventory_has_no_findings_field_leaks() -> None:
    inventory = license_inventory(build_sbom())
    assert inventory["total_components"] >= 1
    assert set(inventory) == {"total_components", "declared", "undeclared", "copyleft_review"}
    assert isinstance(inventory["copyleft_review"], list)
    assert "ENCRYPTION_KEY" not in json.dumps(inventory)


def test_sbom_check_writes_and_verifies_output(tmp_path: Path) -> None:
    target = tmp_path / "sbom.json"
    assert sbom_main(["--output", str(target)]) == 0
    assert json.loads(target.read_text(encoding="utf-8")) == build_sbom()
    assert sbom_main(["--check", "--output", str(target)]) == 0

    target.write_text("{}", encoding="utf-8")
    assert sbom_main(["--check", "--output", str(target)]) == 1
