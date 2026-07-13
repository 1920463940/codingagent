import shutil
import subprocess
from pathlib import Path

import pytest


ROOT = Path(__file__).resolve().parents[1]


def run_bash(script: str) -> subprocess.CompletedProcess[str]:
    bash = shutil.which("bash")
    if bash is None:
        pytest.skip("bash is not available")
    probe = subprocess.run(
        [bash, "-lc", "printf ok"],
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )
    if probe.returncode != 0 or probe.stdout != "ok":
        pytest.skip("bash is not usable in this environment")
    return subprocess.run(
        [bash, "-lc", script],
        cwd=ROOT,
        text=True,
        encoding="utf-8",
        errors="replace",
        capture_output=True,
        check=False,
    )


def test_cnb_proxy_url_and_host_are_computed_without_git_changes():
    result = run_bash(
        """
        set -euo pipefail
        source ./start.sh
        export CNB_VSCODE_PROXY_URI='https://abc123-{{port}}.cnb.run'
        FRONTEND_URL="$(build_frontend_url)"
        CNB_FRONTEND_HOST="$(extract_hostname "$FRONTEND_URL")"
        printf '%s\n%s\n' "$FRONTEND_URL" "$CNB_FRONTEND_HOST"
        """
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.splitlines() == [
        "https://abc123-5173.cnb.run",
        "abc123-5173.cnb.run",
    ]


def test_cnb_allowed_hosts_merge_existing_value():
    result = run_bash(
        """
        set -euo pipefail
        source ./start.sh
        export __VITE_ADDITIONAL_SERVER_ALLOWED_HOSTS='old-5173.cnb.run,local.test'
        build_allowed_hosts 'abc123-5173.cnb.run'
        """
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "abc123-5173.cnb.run,old-5173.cnb.run,local.test"


def test_non_cnb_frontend_url_is_localhost():
    result = run_bash(
        """
        set -euo pipefail
        source ./start.sh
        unset CNB_VSCODE_PROXY_URI
        build_frontend_url
        """
    )

    assert result.returncode == 0, result.stderr
    assert result.stdout.strip() == "http://127.0.0.1:5173"


def test_vite_config_uses_dynamic_hosts_and_backend_port_8000():
    config = (ROOT / "web/frontend/vite.config.ts").read_text(encoding="utf-8")

    assert "allowedHosts: true" not in config
    assert ".cnb.run" not in config
    assert "8080" not in config
    assert 'host: "0.0.0.0"' in config
    assert "port: 5173" in config
    assert "strictPort: true" in config
    assert 'target: "http://127.0.0.1:8000"' in config
    assert "changeOrigin: true" in config


def test_frontend_uses_relative_api_paths_only():
    source = "\n".join(
        path.read_text(encoding="utf-8")
        for path in (ROOT / "web/frontend/src").rglob("*")
        if path.is_file() and path.suffix in {".ts", ".tsx", ".css"}
    )

    assert "localhost" not in source
    assert "127.0.0.1" not in source
    assert "8000" not in source
    assert "8080" not in source
    assert '"/api/task"' in source
    assert '"/api/health"' in source
