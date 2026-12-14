"""Build the in-browser (stlite) version of IssueLens into a static folder.

Usage:  python scripts/build_web.py [OUT_DIR]      (default: _site)

The output is a plain static site (index.html + the app's Python modules) that
GitHub Pages or any static host can serve. Python runs in the visitor's browser
via Pyodide, so there is no server and no server-side secret.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
ENTRYPOINT = "app.py"
PACKAGE = "issuelens"


def modules() -> list:
    """The Streamlit entrypoint plus every module of the issuelens package (POSIX paths)."""
    return [ENTRYPOINT] + sorted(p.relative_to(ROOT).as_posix() for p in (ROOT / PACKAGE).glob("*.py"))


def build_id() -> str:
    sha = os.environ.get("GITHUB_SHA")
    if sha:
        return sha[:12]
    try:
        return subprocess.check_output(["git", "rev-parse", "--short=12", "HEAD"], cwd=ROOT, text=True).strip()
    except Exception:
        return "dev"


def main(out: str = "_site") -> int:
    out_dir = (ROOT / out).resolve()
    files = modules()
    if not (ROOT / ENTRYPOINT).is_file() or not (ROOT / PACKAGE / "__init__.py").is_file():
        print(f"error: {ENTRYPOINT} or the {PACKAGE} package is missing", file=sys.stderr)
        return 1
    # app.py must be the only top-level module: anything else would not be shipped.
    extra = sorted(p.name for p in ROOT.glob("*.py") if p.name != ENTRYPOINT)
    if extra:
        print(f"error: top-level modules {extra} are not shipped; move them into {PACKAGE}/", file=sys.stderr)
        return 1

    if out_dir.exists():
        shutil.rmtree(out_dir)
    out_dir.mkdir(parents=True)
    for m in files:
        (out_dir / m).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / m, out_dir / m)

    html = (ROOT / "web" / "index.html").read_text(encoding="utf-8")
    if "/*FILES*/[]" not in html or "__BUILD_ID__" not in html:
        print("error: web/index.html is missing its build placeholders", file=sys.stderr)
        return 1
    html = html.replace("/*FILES*/[]", json.dumps(files)).replace("__BUILD_ID__", build_id())
    (out_dir / "index.html").write_text(html, encoding="utf-8")
    (out_dir / ".nojekyll").write_text("", encoding="utf-8")
    print(f"built {len(files)} modules into {out_dir}")
    return 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:2]))
