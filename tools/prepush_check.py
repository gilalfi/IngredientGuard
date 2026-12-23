"""Pre-push hygiene check: what *would be committed* must contain no secrets, build artifacts or large files.

    python tools/prepush_check.py            # before or after `git init`
    python tools/prepush_check.py --release  # also fail while the GitHub URL placeholder is unset

The file list comes from git itself (`git ls-files --cached --others --exclude-standard`), so .gitignore
is honored exactly. Before `git init`, a throwaway git dir outside the project is used and then deleted.
Exit code 0 = clean, 1 = problems found.
"""
from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PLACEHOLDER = "YOUR_GITHUB_USERNAME"
MAX_BYTES = 1_000_000

FORBIDDEN = [
    (re.compile(r"(^|/)\.env$"), "local .env file (only .env.example belongs in git)"),
    (re.compile(r"(^|/)(\.venv|venv|node_modules|__pycache__|\.pytest_cache)/"), "environment/cache directory"),
    (re.compile(r"^extension/(out|out-test|bundled)/"), "extension build output"),
    (re.compile(r"^extension/(README\.md|LICENSE)$"), "generated copy (scripts/bundle-pipeline.mjs)"),
    (re.compile(r"\.(vsix|sqlite3?|db|parquet|pyc|egg-info)$|\.egg-info/"), "build artifact or binary dataset"),
    (re.compile(r"^data/(raw|build)/"), "raw/built full-scale dataset"),
]
SECRETS = [
    (re.compile(r"sk-(?:proj-)?[A-Za-z0-9_-]{20,}"), "OpenAI-style API key"),
    (re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}"), "Anthropic API key"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{30,}"), "GitHub token"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS access key id"),
    (re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"), "private key"),
    (re.compile(r"(?i)(?:api[_-]?key|secret|token|password)\s*[:=]\s*['\"][A-Za-z0-9_\-]{16,}['\"]"), "hard-coded credential"),
]


def candidate_files() -> list[str]:
    args = ["ls-files", "--cached", "--others", "--exclude-standard"]
    if (ROOT / ".git").exists():
        out = subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout
    else:
        tmp = Path(tempfile.mkdtemp(prefix="ig-prepush-"))
        try:
            git = ["git", f"--git-dir={tmp / 'git'}", f"--work-tree={ROOT}"]
            subprocess.run([*git, "init", "-q"], cwd=ROOT, check=True)
            out = subprocess.run([*git, *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout
        finally:
            shutil.rmtree(tmp, ignore_errors=True)
    return sorted(line for line in out.splitlines() if line.strip())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--release", action="store_true", help="Fail if the repository URL placeholder is still present")
    args = ap.parse_args()

    files = candidate_files()
    problems: list[str] = []
    placeholder_hits: list[str] = []
    total = 0
    for rel in files:
        path = ROOT / rel
        for regex, why in FORBIDDEN:
            if regex.search(rel):
                problems.append(f"{rel}: {why}")
        try:
            size = path.stat().st_size
        except OSError:
            continue
        total += size
        if size > MAX_BYTES:
            problems.append(f"{rel}: {size / 1e6:.1f} MB exceeds {MAX_BYTES / 1e6:.0f} MB")
        if size > MAX_BYTES or rel.endswith("package-lock.json"):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (UnicodeDecodeError, OSError):
            continue
        for regex, why in SECRETS:
            if regex.search(text):
                problems.append(f"{rel}: possible {why}")
        if PLACEHOLDER in text and rel != "tools/prepush_check.py":
            placeholder_hits.append(rel)

    print(f"{len(files)} files would be committed ({total / 1e6:.2f} MB total).")
    config_hits = [h for h in placeholder_hits if h == "extension/package.json"]
    print(f"Placeholder '{PLACEHOLDER}': set in {config_hits or 'nowhere'}; "
          f"also mentioned in {[h for h in placeholder_hits if h not in config_hits]}")
    if args.release and config_hits:
        problems.append(f"extension/package.json: repository.url still contains {PLACEHOLDER}")
    if problems:
        print("\nPROBLEMS:")
        print("\n".join(f"  - {p}" for p in problems))
        return 1
    print("OK: no secrets, build artifacts, generated copies or large files in the commit set.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
