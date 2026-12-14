"""Package the Chrome extension into a zip for the Chrome Web Store or "Load unpacked".

Usage:  python scripts/build_extension.py [OUT_DIR]      (default: dist/)
"""

from __future__ import annotations

import json
import re
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXT = ROOT / "extension"
FILES = ["manifest.json", "lib.js", "content.js", "background.js", "options.html", "options.css", "options.js",
         "icons/icon16.png", "icons/icon32.png", "icons/icon48.png", "icons/icon128.png"]


def package_version() -> str:
    text = (ROOT / "issuelens" / "__init__.py").read_text(encoding="utf-8")
    match = re.search(r'^__version__\s*=\s*"([^"]+)"', text, re.M)
    if not match:
        raise SystemExit("could not read issuelens.__version__")
    return match.group(1)


def main() -> int:
    out_dir = Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT / "dist"
    manifest = json.loads((EXT / "manifest.json").read_text(encoding="utf-8"))
    version = package_version()
    if manifest.get("version") != version:
        print(f"extension/manifest.json version {manifest.get('version')} != issuelens {version}", file=sys.stderr)
        return 1
    missing = [f for f in FILES if not (EXT / f).is_file()]
    extra = sorted(str(p.relative_to(EXT)) for p in EXT.rglob("*")
                   if p.is_file() and str(p.relative_to(EXT)) not in FILES and "tests" not in p.parts)
    if missing or extra:
        print(f"missing: {missing}  not packaged (add to FILES or remove): {extra}", file=sys.stderr)
        return 1
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"issuelens-extension-{version}.zip"
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in FILES:
            zf.write(EXT / name, name)
    print(target)
    return 0


if __name__ == "__main__":
    sys.exit(main())
