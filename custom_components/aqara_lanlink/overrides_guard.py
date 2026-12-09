"""Detect local edits to shipped overrides.py files and rescue them.

HACS replaces custom_components/aqara_lanlink/ on every update, so an edit to
a shipped device/models/<pkg>/overrides.py is lost silently. The release
workflow records a SHA-256 of every shipped overrides.py in
overrides_manifest.json; at startup a mismatch means the user edited the
file, and the edited copy is saved to the user override folder, where
updates never touch it.

Standard library only, and no relative imports: the release workflow runs
this file directly with `python3 -I overrides_guard.py write-manifest`.
"""
from __future__ import annotations

import hashlib
import json
import os
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

MANIFEST_NAME = "overrides_manifest.json"

RESCUE_HEADER = (
    "# Rescued by aqara_lanlink from a locally edited shipped overrides.py.\n"
    "# This copy keeps applying after integration updates. It still holds the\n"
    "# shipped entries of the version it was copied from: delete every entry\n"
    "# you did not write yourself, or it will hide fixes in later releases.\n"
    "# See docs/overrides.md (Local customisation).\n"
)


@dataclass
class RescueResult:
    """Outcome of rescue_modified: packages copied, already present, failed."""

    copied: list[str] = field(default_factory=list)
    already_present: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)


def models_dir(integration_dir: Path) -> Path:
    return integration_dir / "device" / "models"


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def compute_manifest(integration_dir: Path) -> dict[str, str]:
    """Return {package_dir_name: sha256} for every shipped overrides.py."""
    return {
        path.parent.name: _sha256(path)
        for path in sorted(models_dir(integration_dir).glob("*/overrides.py"))
        if not path.parent.name.startswith("_")
    }


def write_manifest(integration_dir: Path) -> Path:
    path = integration_dir / MANIFEST_NAME
    path.write_text(
        json.dumps(compute_manifest(integration_dir), indent=2, sort_keys=True)
        + "\n",
        encoding="utf-8",
    )
    return path


def find_modified(integration_dir: Path) -> list[str] | None:
    """Packages whose overrides.py differs from the shipped manifest.

    None when there is no usable manifest (development checkout, manual git
    install, or a corrupt file): edits cannot be detected there.
    """
    path = integration_dir / MANIFEST_NAME
    try:
        shipped = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(shipped, dict):
        return None
    current = compute_manifest(integration_dir)
    return sorted(
        pkg for pkg, digest in shipped.items()
        if pkg in current and current[pkg] != digest
    )


def rescue_text(text: str) -> str:
    """Rewrite a shipped overrides.py for the user folder.

    Only the documented idiom `Path(__file__).parent` is rewritten (to
    DATA_DIR, which the user-layer loader injects as the shipped package
    directory); it would otherwise point at the user folder after the copy.
    Any other way of locating files next to the module is copied unchanged.
    The header is comments only so a `from __future__` import in the original
    stays legal.
    """
    return RESCUE_HEADER + text.replace("Path(__file__).parent", "DATA_DIR")


def rescue_modified(
    integration_dir: Path, modified: list[str], user_dir: Path,
) -> RescueResult:
    """Copy each modified shipped overrides.py to <user_dir>/<pkg>.py.

    Never overwrites an existing user file. A package that cannot be read
    or written (filesystem error, not UTF-8) is recorded in `failed` and the
    rest are still copied. Each copy is written atomically, so a failure
    never leaves a half-written user file behind.
    """
    result = RescueResult()
    for pkg in modified:
        target = user_dir / f"{pkg}.py"
        try:
            if target.exists():
                result.already_present.append(pkg)
                continue
            source = models_dir(integration_dir) / pkg / "overrides.py"
            text = rescue_text(source.read_text(encoding="utf-8"))
            user_dir.mkdir(parents=True, exist_ok=True)
            _write_atomic(target, text)
        except (OSError, ValueError):
            result.failed.append(pkg)
            continue
        result.copied.append(pkg)
    return result


def _write_atomic(target: Path, text: str) -> None:
    """Write `text` to `target` via a temp file in the same dir + os.replace."""
    fd, tmp = tempfile.mkstemp(
        dir=target.parent, prefix=f".{target.stem}.", suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(text)
        os.replace(tmp, target)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def main(argv: list[str]) -> int:
    if argv[1:] == ["write-manifest"]:
        path = write_manifest(Path(__file__).resolve().parent)
        print(f"wrote {path}")
        return 0
    print("usage: overrides_guard.py write-manifest", file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv))
