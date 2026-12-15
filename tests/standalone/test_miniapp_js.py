"""Standalone test running the Node.js Mini App JavaScript test suite."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path


def test_miniapp_javascript_suite() -> None:
    """Run ``node --test tests/js/miniapp.test.mjs`` and require zero failures."""
    node_bin = shutil.which("node")
    assert node_bin is not None, "Node.js is required to run Mini App JS tests"
    repo_root = Path(__file__).resolve().parents[2]
    result = subprocess.run(  # noqa: S603
        [node_bin, "--test", "tests/js/miniapp.test.mjs"],
        cwd=repo_root,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, (
        f"Mini App JS tests failed (rc={result.returncode}):\n{result.stdout}\n{result.stderr}"
    )
