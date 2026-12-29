"""Generate a valid SPDX 2.3 JSON Software Bill of Materials (SBOM).

Zero external dependencies — inspects installed package metadata directly via
`importlib.metadata` and writes `build/sbom.spdx.json` by default.
"""

from __future__ import annotations

import argparse
import importlib.metadata as md
import json
import re
import uuid
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _spdx_id(name: str, version: str) -> str:
    safe = re.sub(r"[^A-Za-z0-9.-]", "-", f"{name}-{version}")
    return f"SPDXRef-Package-{safe}"


def _extract_license(meta: md.PackageMetadata) -> str:
    expr = (meta.get("License-Expression") or "").strip()
    if expr:
        return expr
    lic = (meta.get("License") or "").strip()
    if lic and "\n" not in lic and len(lic) <= 64:
        return lic
    classifiers = [c for c in meta.get_all("Classifier", []) if c.startswith("License :: ")]
    if classifiers:
        return classifiers[0].split("::")[-1].strip()
    return "NOASSERTION"


def _app_version() -> str:
    text = (ROOT / "app" / "__init__.py").read_text(encoding="utf-8")
    m = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    return m.group(1) if m else "0.0.0"


def build_sbom(output_path: Path) -> dict:
    app_ver = _app_version()
    now = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    doc_id = f"https://github.com/shreevv/Youtube-Playlist-Downloader/spdx/{uuid.uuid4()}"

    packages: list[dict] = [
        {
            "name": "youtube-playlist-downloader",
            "SPDXID": "SPDXRef-RootPackage",
            "versionInfo": app_ver,
            "downloadLocation": "https://github.com/shreevv/Youtube-Playlist-Downloader",
            "filesAnalyzed": False,
            "licenseConcluded": "MIT",
            "licenseDeclared": "MIT",
            "copyrightText": "Copyright (c) 2026 YouTube Playlist Downloader Contributors",
        }
    ]
    relationships: list[dict] = [
        {
            "spdxElementId": "SPDXRef-DOCUMENT",
            "relationshipType": "DESCRIBES",
            "relatedSpdxElement": "SPDXRef-RootPackage",
        }
    ]

    seen: dict[str, md.Distribution] = {}
    for dist in md.distributions():
        name = (dist.metadata.get("Name") or "").strip()
        if not name:
            continue
        key = name.lower().replace("_", "-")
        if key not in seen:
            seen[key] = dist

    for key in sorted(seen):
        dist = seen[key]
        meta = dist.metadata
        name = meta["Name"].strip()
        version = (meta.get("Version") or "0.0.0").strip()
        spdx_id = _spdx_id(name, version)
        lic = _extract_license(meta)
        homepage = (meta.get("Home-page") or "").strip() or "NOASSERTION"
        packages.append(
            {
                "name": name,
                "SPDXID": spdx_id,
                "versionInfo": version,
                "downloadLocation": homepage,
                "filesAnalyzed": False,
                "licenseConcluded": "NOASSERTION",
                "licenseDeclared": lic,
                "externalRefs": [
                    {
                        "referenceCategory": "PACKAGE-MANAGER",
                        "referenceType": "purl",
                        "referenceLocator": f"pkg:pypi/{key}@{version}",
                    }
                ],
            }
        )
        relationships.append(
            {
                "spdxElementId": "SPDXRef-RootPackage",
                "relationshipType": "DEPENDS_ON",
                "relatedSpdxElement": spdx_id,
            }
        )

    doc = {
        "spdxVersion": "SPDX-2.3",
        "dataLicense": "CC0-1.0",
        "SPDXID": "SPDXRef-DOCUMENT",
        "name": f"YouTube Playlist Downloader {app_ver} SBOM",
        "documentNamespace": doc_id,
        "creationInfo": {
            "created": now,
            "creators": ["Tool: packaging/generate_sbom.py"],
        },
        "packages": packages,
        "relationships": relationships,
    }
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")
    return doc


def main() -> int:
    parser = argparse.ArgumentParser(description="Generate SPDX 2.3 JSON SBOM.")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "build" / "sbom.spdx.json",
        help="Destination path for the SPDX JSON file.",
    )
    args = parser.parse_args()
    doc = build_sbom(args.output)
    print(f"Wrote SPDX 2.3 SBOM with {len(doc['packages'])} packages to {args.output}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
