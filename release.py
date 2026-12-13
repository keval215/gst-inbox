"""Build the versioned release zip from the committed files.

Usage:
    python release.py            # writes dist/gst-inbox-v<version>.zip

Only files tracked by git go in, so .env, data/, models/ and local tooling folders never do.
Commit everything first; the script refuses to build from a dirty tree.
"""

import hashlib
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FORBIDDEN_PREFIX = ("data/", "models/", ".venv/", ".claude/", "dist/")
FORBIDDEN_SUFFIX = (".db", ".db-wal", "secret.key")
REQUIRED = ("README.md", "CHANGELOG.md", "install.py", "requirements.txt", ".env.example", "app/main.py",
            "samples/manifest.csv", "docs/accuracy-report.md", "docs/gst-rules.md")


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout.strip()


def main() -> int:
    sys.path.insert(0, str(ROOT))
    from app import __version__

    if git("status", "--porcelain"):
        print("The working tree has uncommitted changes. Commit them first.")
        return 1
    out = ROOT / "dist" / f"gst-inbox-v{__version__}.zip"
    out.parent.mkdir(exist_ok=True)
    commit = git("rev-parse", "--short", "HEAD")
    subprocess.run(["git", "archive", "--format=zip", f"--prefix=gst-inbox-{__version__}/", "-o", str(out), "HEAD"],
                   cwd=ROOT, check=True)

    with zipfile.ZipFile(out) as archive:
        names = [n.split("/", 1)[1] for n in archive.namelist() if "/" in n and not n.endswith("/")]
        bad = [n for n in names if n == ".env" or n.startswith(FORBIDDEN_PREFIX) or n.endswith(FORBIDDEN_SUFFIX)]
        missing = [r for r in REQUIRED if r not in names]
    if bad or missing:
        out.unlink()
        print("Not built. Forbidden files:", bad, "Missing files:", missing)
        return 1
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    print(f"Built {out.relative_to(ROOT)}: {len(names)} files, {out.stat().st_size / 1_048_576:.1f} MB, "
          f"version {__version__}, commit {commit}")
    print(f"sha256 {digest}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
