"""Exercise the normal pytest entry point with cloud settings in its parent environment."""

import os
import shutil
import subprocess
import sys
from pathlib import Path


def test_pytest_removes_inherited_cloud_settings_and_refuses_external_http(tmp_path):
    shutil.copyfile(Path(__file__).with_name("conftest.py"), tmp_path / "conftest.py")
    (tmp_path / "test_probe.py").write_text("""
import os
import socket

import httpx
import pytest


def test_probe(monkeypatch):
    assert not any(name.startswith(("EVALOPS_LANGFUSE_", "EVALOPS_TELEMETRY_", "EVALOPS_HTTP_TARGET_", "EVALOPS_LLM_")) for name in os.environ)
    assert os.environ["EVALOPS_TEST_PROBE"] == "keep"
    monkeypatch.setattr(socket, "getaddrinfo", lambda *a, **kw: pytest.fail("DNS must not be attempted"))
    with pytest.raises(RuntimeError, match="non-loopback HTTP"):
        httpx.get("https://outside.test/", trust_env=False)
""")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", str(tmp_path)],
        cwd=tmp_path,
        env=os.environ | {
            "EVALOPS_LANGFUSE_BASE_URL": "https://fixture.test",
            "EVALOPS_LANGFUSE_PUBLIC_KEY": "fake-public",
            "EVALOPS_LANGFUSE_SECRET_KEY": "fake-secret",
            "EVALOPS_LANGFUSE_PROJECT_ID": "fake-project",
            "EVALOPS_TELEMETRY_APPROVED_DESTINATION": "https://fixture.test",
            "EVALOPS_TELEMETRY_READBACK_REQUESTS": "3",
            "EVALOPS_HTTP_TARGET_APPROVED_ENDPOINTS": "https://fixture.test/evaluate",
            "EVALOPS_HTTP_TARGET_TOKEN_FIXTURE": "fake-target-token",
            "EVALOPS_TEST_PROBE": "keep",
        },
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
