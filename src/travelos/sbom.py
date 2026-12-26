"""Deterministic CycloneDX 1.5 SBOM from installed metadata and npm lockfiles.

Uses only the Python standard library. Licences are taken from package metadata
when declared; missing licences are recorded as NOASSERTION rather than guessed.
Copyleft/weak-copyleft licences are listed for owner review, never silently
accepted or rejected.
"""

from __future__ import annotations

import argparse
import json
import re
import uuid
from collections.abc import Sequence
from importlib import metadata
from pathlib import Path
from typing import Any

from travelos import __version__, __version_name__
from travelos.resources import in_source_checkout

NOASSERTION: list[dict[str, Any]] = [{"license": {"name": "NOASSERTION"}}]
COPYLEFT_MARKERS = ("GPL", "LGPL", "AGPL", "MPL", "EPL", "CDDL", "EUPL", "CC-BY-SA")
LOCKFILES = (Path("web/dashboard/package-lock.json"), Path("web/site/package-lock.json"))


def _pypi_components() -> list[dict[str, Any]]:
    components: list[dict[str, Any]] = []
    for dist in metadata.distributions():
        name = dist.metadata.get("Name")
        version = dist.version
        if not name or not version or name.lower().replace("_", "-") == "travelos":
            continue
        canonical = re.sub(r"[-_.]+", "-", name).lower()
        expression = dist.metadata.get("License-Expression")
        raw_license = dist.metadata.get("License")
        if expression:
            licenses: list[dict[str, Any]] = [{"expression": expression}]
        elif raw_license and len(raw_license) <= 80 and "\n" not in raw_license:
            licenses = [{"license": {"name": raw_license}}]
        else:
            licenses = list(NOASSERTION)
        components.append(
            {
                "type": "library",
                "name": canonical,
                "version": version,
                "purl": f"pkg:pypi/{canonical}@{version}",
                "licenses": licenses,
            }
        )
    return components


def _npm_components(root: Path) -> list[dict[str, Any]]:
    components: list[dict[str, Any]] = []
    for relative in LOCKFILES:
        path = (root / relative) if in_source_checkout() else Path(relative)
        if not path.is_file():
            continue
        lock = json.loads(path.read_text(encoding="utf-8"))
        for package_path, info in lock.get("packages", {}).items():
            if not package_path or not isinstance(info, dict):
                continue
            name = info.get("name") or package_path.rsplit("node_modules/", 1)[-1]
            version = info.get("version")
            if not name or not version:
                continue
            components.append(
                {
                    "type": "library",
                    "name": name,
                    "version": str(version),
                    "purl": f"pkg:npm/{name}@{version}",
                    "licenses": list(NOASSERTION),
                }
            )
    return components


def build_sbom(*, root: Path | None = None) -> dict[str, Any]:
    """Return a deterministic CycloneDX document for this installation."""

    by_purl: dict[str, dict[str, Any]] = {}
    for component in _pypi_components() + _npm_components(root or Path.cwd()):
        by_purl.setdefault(component["purl"], component)
    serial = uuid.uuid5(uuid.NAMESPACE_URL, f"travelos:{__version__}:sbom-v1")
    return {
        "bomFormat": "CycloneDX",
        "specVersion": "1.5",
        "serialNumber": f"urn:uuid:{serial}",
        "version": 1,
        "metadata": {
            "component": {
                "type": "application",
                "name": "travelos",
                "version": __version__,
                "purl": f"pkg:pypi/travelos@{__version__}",
                "licenses": [{"expression": "MIT"}],
                "properties": [{"name": "travelos:version_name", "value": __version_name__}],
            },
            "tools": [{"name": "travelos.sbom", "version": __version__}],
        },
        "components": [by_purl[purl] for purl in sorted(by_purl)],
    }


def license_inventory(bom: dict[str, Any]) -> dict[str, Any]:
    """Summarise declared vs NOASSERTION licences and flag copyleft for review."""

    declared = 0
    undeclared = 0
    copyleft_review: list[str] = []
    for component in bom.get("components", []):
        licenses = component.get("licenses", [])
        names = [
            item.get("expression") or (item.get("license") or {}).get("name", "")
            for item in licenses
            if isinstance(item, dict)
        ]
        meaningful = [name for name in names if name and name.upper() != "NOASSERTION"]
        if not meaningful:
            undeclared += 1
            continue
        declared += 1
        text = " ".join(meaningful).upper()
        if any(marker in text for marker in COPYLEFT_MARKERS):
            copyleft_review.append(component["purl"])
    return {
        "total_components": len(bom.get("components", [])),
        "declared": declared,
        "undeclared": undeclared,
        "copyleft_review": sorted(copyleft_review),
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=Path("dist/travelos-sbom.json"))
    parser.add_argument("--check", action="store_true", help="Fail if the SBOM file is stale")
    args = parser.parse_args(argv)

    text = json.dumps(build_sbom(), indent=2, ensure_ascii=False) + "\n"
    if args.check:
        existing = args.output.read_text(encoding="utf-8") if args.output.is_file() else None
        if existing != text:
            print(f"SBOM is stale or missing: run `travelos sbom` to write {args.output}")
            return 1
        print(f"SBOM is current: {args.output}")
        return 0
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(text, encoding="utf-8")
    inventory = license_inventory(json.loads(text))
    print(
        f"Wrote {args.output} ({inventory['total_components']} components; "
        f"{inventory['declared']} declared, {inventory['undeclared']} NOASSERTION, "
        f"{len(inventory['copyleft_review'])} copyleft for review)"
    )
    return 0


if __name__ == "__main__":  # pragma: no cover - CLI entry point
    raise SystemExit(main())
