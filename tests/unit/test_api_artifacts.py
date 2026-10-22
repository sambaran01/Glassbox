"""Transport metadata must not rewrite an immutable package manifest."""

from __future__ import annotations

import hashlib
import json
import zipfile
from pathlib import Path

from glassbox.api.artifacts import create_package_archive
from glassbox.artifacts.package import verify_manifest


def _package(path: Path) -> Path:
    path.mkdir()
    content = b"# generated training entrypoint\n"
    (path / "training.py").write_bytes(content)
    manifest = {
        "manifest_schema_version": 1,
        "files": {
            "training.py": {
                "sha256": hashlib.sha256(content).hexdigest(),
                "size_bytes": len(content),
            }
        },
    }
    (path / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return path


def test_package_export_contains_separate_trust_history_without_mutation(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    home.mkdir()
    package = _package(home / "package")
    original_manifest = (package / "manifest.json").read_bytes()
    trust_document = {
        "status": "Superseded",
        "eligible_for_analysis": True,
        "evidence_integrity": "present",
        "events": [],
        "evidence_sha256": ["a" * 64],
    }

    archive_path = create_package_archive(package, home, trust_document=trust_document)

    assert verify_manifest(package) == []
    assert (package / "manifest.json").read_bytes() == original_manifest
    with zipfile.ZipFile(archive_path) as archive:
        assert "glassbox-artifact-trust.json" in archive.namelist()
        assert (
            json.loads(archive.read("glassbox-artifact-trust.json")) == trust_document
        )
        assert archive.read("manifest.json") == original_manifest
