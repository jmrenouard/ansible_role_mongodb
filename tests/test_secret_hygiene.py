"""Regression tests ensuring virtualenvs and hardcoded provider tokens stay untracked."""

from __future__ import annotations

import pathlib
import re
import subprocess
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parent.parent

ROOT_VENV_SEGMENTS = frozenset({"venv", ".venv", "env", "ENV"})
NESTED_VENV_DIRS = frozenset({"venv", ".venv"})

# Build prefix literals via concatenation so this test file never embeds matching literals.
TOKEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("github_classic_token", re.compile(r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{36,}\b")),
    ("github_fine_grained_pat", re.compile(r"\bgithub_" + r"pat_[A-Za-z0-9_]{20,}\b")),
    ("hashicorp_vault_hvs_token", re.compile(r"\bhvs\.[A-Za-z0-9_-]{20,}\b")),
    ("hashicorp_vault_service_token", re.compile(r"\bs\.[A-Za-z0-9]{24}\b")),
    ("grafana_cloud_token", re.compile(r"\b" + "glc_" + "eyJ" + r"[A-Za-z0-9+/=_-]+")),
    (
        "grafana_cloud_api_key",
        re.compile(r"grafana_cloud_api_key\s*:\s*[\"']?" + "eyJr" + "Ijoi" + r"[A-Za-z0-9+/=_-]*"),
    ),
)


def _git_tracked_paths() -> list[str]:
    """Return all repository-relative tracked paths from git ls-files -z."""
    proc = subprocess.run(
        ["git", "-C", str(REPO_ROOT), "ls-files", "-z"],
        capture_output=True,
        check=True,
    )
    return [
        entry.decode("utf-8", errors="surrogateescape")
        for entry in proc.stdout.split(b"\0")
        if entry
    ]


class TestSecretHygiene(unittest.TestCase):
    """Guard against committed virtual environments and leaked provider tokens."""

    def test_gitignore_excludes_virtualenvs(self) -> None:
        """Verify .gitignore contains explicit exclusions for venv/ and .venv/."""
        gitignore_path = REPO_ROOT / ".gitignore"
        self.assertTrue(gitignore_path.is_file(), ".gitignore must exist at repository root")
        entries = {
            line.strip()
            for line in gitignore_path.read_text(encoding="utf-8").splitlines()
            if line.strip() and not line.lstrip().startswith("#")
        }
        self.assertIn("venv/", entries)
        self.assertIn(".venv/", entries)

    def test_no_virtualenv_files_tracked(self) -> None:
        """Fail if any tracked path lives in a root env directory or any venv/.venv directory."""
        offending: list[str] = []
        for rel_path in _git_tracked_paths():
            parts = pathlib.PurePosixPath(rel_path).parts
            if not parts:
                continue
            if parts[0] in ROOT_VENV_SEGMENTS or any(seg in NESTED_VENV_DIRS for seg in parts):
                offending.append(rel_path)
        self.assertEqual(offending, [], f"Tracked virtualenv paths found: {offending}")

    def test_no_hardcoded_provider_tokens_in_tracked_files(self) -> None:
        """Scan tracked readable files for GitHub, HashiCorp Vault, and Grafana Cloud tokens."""
        findings: list[tuple[str, int, str]] = []
        for rel_path in _git_tracked_paths():
            file_path = REPO_ROOT / rel_path
            if file_path.is_symlink() or not file_path.is_file():
                continue
            try:
                raw = file_path.read_bytes()
            except OSError:
                continue
            if b"\x00" in raw:
                continue
            text = raw.decode("utf-8", errors="ignore")
            for token_name, pattern in TOKEN_PATTERNS:
                for match in pattern.finditer(text):
                    line_no = text.count("\n", 0, match.start()) + 1
                    findings.append((rel_path, line_no, token_name))
        self.assertEqual(
            findings,
            [],
            f"Hardcoded provider token pattern matched (file, line, type): {findings}",
        )


if __name__ == "__main__":
    unittest.main()
