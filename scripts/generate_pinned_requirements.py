"""Generate hash-pinned requirements.txt from the active venv using PyPI JSON digests."""

from __future__ import annotations

import pathlib
from concurrent.futures import ThreadPoolExecutor
from importlib import metadata
from urllib.parse import quote

import requests


def _fetch_hashes(pkg_line: str) -> str:
    if "==" not in pkg_line or pkg_line.startswith("#"):
        return pkg_line
    name, version = pkg_line.split("==", 1)
    url = f"https://pypi.org/pypi/{quote(name)}/{quote(version)}/json"
    try:
        resp = requests.get(
            url,
            headers={"User-Agent": "kenya-price-intel-hash-pinner/0.1"},
            timeout=15,
        )
        resp.raise_for_status()
        data = resp.json()
        hashes = sorted(
            {
                entry["digests"]["sha256"]
                for entry in data.get("urls", [])
                if entry.get("digests", {}).get("sha256")
            }
        )
        if not hashes:
            return pkg_line
        hash_flags = " \\\n    ".join(f"--hash=sha256:{h}" for h in hashes)
        return f"{pkg_line} \\\n    {hash_flags}"
    except Exception:
        return pkg_line


def main() -> int:
    """Pin installed packages with SHA-256 hashes from PyPI JSON metadata."""
    pkgs = sorted(
        {
            f"{dist.metadata['Name']}=={dist.version}"
            for dist in metadata.distributions()
            if dist.metadata.get("Name")
        },
        key=str.lower,
    )
    with ThreadPoolExecutor(max_workers=12) as pool:
        pinned = list(pool.map(_fetch_hashes, pkgs))

    hashed = sum(1 for item in pinned if "--hash=sha256:" in item)
    pathlib.Path("requirements.txt").write_text("\n".join(pinned) + "\n", encoding="utf-8")
    print(f"Wrote requirements.txt: {len(pinned)} packages ({hashed} hash-pinned)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
