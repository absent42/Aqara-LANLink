"""Tests for overrides_guard: shipped-file manifest and rescue copies."""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

from custom_components.aqara_lanlink import overrides_guard as guard


def _integration(tmp_path: Path, files: dict[str, str]) -> Path:
    root = tmp_path / "aqara_lanlink"
    for pkg, text in files.items():
        d = root / "device" / "models" / pkg
        d.mkdir(parents=True)
        (d / "overrides.py").write_text(text)
    return root


def test_compute_manifest_hashes_each_package(tmp_path):
    root = _integration(tmp_path, {"a_pkg": "A = 1\n", "b_pkg": "B = 2\n"})
    m = guard.compute_manifest(root)
    assert sorted(m) == ["a_pkg", "b_pkg"]
    assert all(len(v) == 64 for v in m.values())


def test_find_modified_none_without_manifest(tmp_path):
    root = _integration(tmp_path, {"a_pkg": "A = 1\n"})
    assert guard.find_modified(root) is None


def test_find_modified_reports_only_changed(tmp_path):
    root = _integration(tmp_path, {"a_pkg": "A = 1\n", "b_pkg": "B = 2\n"})
    guard.write_manifest(root)
    (root / "device/models/b_pkg/overrides.py").write_text("B = 3\n")
    assert guard.find_modified(root) == ["b_pkg"]


def test_find_modified_tolerates_corrupt_manifest(tmp_path):
    root = _integration(tmp_path, {"a_pkg": "A = 1\n"})
    (root / guard.MANIFEST_NAME).write_text("{not json")
    assert guard.find_modified(root) is None


def test_rescue_copies_and_rewrites_data_dir(tmp_path):
    src = (
        "from __future__ import annotations\n"
        "from pathlib import Path\n"
        "_raw = (Path(__file__).parent / 'data.json')\n"
    )
    root = _integration(tmp_path, {"a_pkg": src})
    user_dir = tmp_path / "config" / "aqara_lanlink" / "overrides"
    result = guard.rescue_modified(root, ["a_pkg"], user_dir)
    assert result.copied == ["a_pkg"]
    out = (user_dir / "a_pkg.py").read_text()
    assert out.startswith("# Rescued by aqara_lanlink")
    assert "DATA_DIR / 'data.json'" in out
    assert "Path(__file__).parent" not in out
    # Header is comments only, so a __future__ import stays legal.
    compile(out, "a_pkg.py", "exec")


def test_rescue_never_overwrites_existing_user_file(tmp_path):
    root = _integration(tmp_path, {"a_pkg": "A = 1\n"})
    user_dir = tmp_path / "overrides"
    user_dir.mkdir()
    (user_dir / "a_pkg.py").write_text("MINE = 1\n")
    result = guard.rescue_modified(root, ["a_pkg"], user_dir)
    assert result.copied == []
    assert result.already_present == ["a_pkg"]
    assert (user_dir / "a_pkg.py").read_text() == "MINE = 1\n"


def test_script_writes_manifest_next_to_itself(tmp_path):
    root = _integration(tmp_path, {"a_pkg": "A = 1\n"})
    script = root / "overrides_guard.py"
    script.write_text(Path(guard.__file__).read_text())
    proc = subprocess.run(
        [sys.executable, "-I", str(script), "write-manifest"],
        capture_output=True, text=True, check=False,
    )
    assert proc.returncode == 0, proc.stderr
    manifest = json.loads((root / guard.MANIFEST_NAME).read_text())
    assert list(manifest) == ["a_pkg"]


def test_rescue_reports_non_utf8_file_and_copies_the_rest(tmp_path):
    root = _integration(tmp_path, {"a_pkg": "A = 1\n", "b_pkg": "B = 2\n"})
    (root / "device/models/a_pkg/overrides.py").write_bytes(b"X = '\xff\xfe'\n")
    user_dir = tmp_path / "overrides"
    result = guard.rescue_modified(root, ["a_pkg", "b_pkg"], user_dir)
    assert result.failed == ["a_pkg"]
    assert result.copied == ["b_pkg"]
    assert not (user_dir / "a_pkg.py").exists()
    assert "B = 2" in (user_dir / "b_pkg.py").read_text(encoding="utf-8")


def test_rescue_reports_write_failure(tmp_path):
    root = _integration(tmp_path, {"a_pkg": "A = 1\n"})
    user_dir = tmp_path / "overrides"
    user_dir.write_text("not a folder\n")
    result = guard.rescue_modified(root, ["a_pkg"], user_dir)
    assert result.failed == ["a_pkg"]
    assert result.copied == []


def test_rescue_leaves_no_partial_file_on_write_error(tmp_path, monkeypatch):
    root = _integration(tmp_path, {"a_pkg": "A = 1\n"})
    user_dir = tmp_path / "overrides"

    def boom(src, dst):
        raise OSError("disk full")

    monkeypatch.setattr(guard.os, "replace", boom)
    result = guard.rescue_modified(root, ["a_pkg"], user_dir)
    assert result.failed == ["a_pkg"]
    assert list(user_dir.iterdir()) == []
