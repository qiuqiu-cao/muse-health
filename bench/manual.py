"""Validate the distribution mirror against the published one-file source."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import install


def build():
    path, expected = install.FILES["SKILL.md"]
    data = (install.ROOT / path).read_bytes()
    if install.digest(data) != expected:
        raise ValueError("source checksum mismatch")
    return data


if __name__ == "__main__":
    if build() != (install.ROOT / "dist/muse-health.md").read_bytes():
        raise SystemExit("online skill mirror mismatch")
    print("Distribution bytes match. No clinical evaluation performed.")
