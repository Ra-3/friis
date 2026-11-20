"""The demo must use the configured database pair and surface preparation failures."""

import os
import shutil
import subprocess
from pathlib import Path


def test_demo_preserves_database_urls_and_stops_if_preparation_fails(tmp_path):
    launcher = tmp_path / "start.sh"
    shutil.copyfile(Path(__file__).resolve().parents[1] / "start.sh", launcher)
    (tmp_path / ".env").touch()
    (tmp_path / "frontend" / "node_modules").mkdir(parents=True)
    # Capture the URLs passed by the launcher and simulate a failed migration.
    for program, script in {
        "uv": """
case "$1" in
  sync) exit 0 ;;
esac
printf '%s\n' "$*" "$FRIIS_DATABASE_URL" "$FRIIS_FALLBACK_DATABASE_URL" >> invocations
exit 1
""",
        "lsof": "exit 1",
        "npm": "exit 0",
        "curl": "exit 0",
        "open": "exit 0",
        "xdg-open": "exit 0",
    }.items():
        stub = tmp_path / program
        stub.write_text("#!/bin/sh\n" + script)
        stub.chmod(0o755)
    primary = "postgresql://demo.example.neon.tech/neondb"
    fallback = "postgresql://localhost/friis_fallback"
    result = subprocess.run(
        ["bash", str(launcher), "--demo"],
        env={
            **os.environ,
            "PATH": f"{tmp_path}{os.pathsep}{os.environ['PATH']}",
            "FRIIS_DATABASE_URL": primary,
            "FRIIS_FALLBACK_DATABASE_URL": fallback,
        },
        capture_output=True,
        text=True,
        timeout=5,
    )
    assert result.returncode != 0
    assert "Database preparation failed" in result.stderr
    assert (tmp_path / "invocations").read_text().splitlines() == [
        "run --env-file .env python -m friis.db migrate seed status",
        primary,
        fallback,
    ]
