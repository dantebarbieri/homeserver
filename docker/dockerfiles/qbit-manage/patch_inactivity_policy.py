"""Apply one fail-closed validation exception to the pinned upstream release."""

import argparse
import hashlib
from pathlib import Path


REVISION = "c38da4500cb1315d53d5440c5eded55d2150b56b"
SOURCE_HASHES = {
    "modules/config.py": "34586ba7a52e016362ff9fbf4775f5dc9ada7dce32dad3c5299e250a27b2eafc",
    "modules/util.py": "978fdfc48de07b61624e63dffc62b26de2a0b501f4861fa37bf649c14da592c8",
    "modules/core/share_limits.py": "c3c892444ada81cd4945c1d859897639c640bfffb52d9cfe35124adf80f32d9f",
}
ORIGINAL = '                if self.share_limits[group]["min_seeding_time"] > 0 and self.share_limits[group]["max_ratio"] <= 0:\n'
REPLACEMENT = '''                if (
                    self.share_limits[group]["min_seeding_time"] > 0
                    and self.share_limits[group]["max_ratio"] <= 0
                    and not (
                        self.share_limits[group]["max_ratio"] == -1
                        and self.share_limits[group]["max_seeding_time"] == -1
                        and self.share_limits[group]["max_last_active"] > 0
                    )
                ):
'''


def verify_source(name, source):
    actual = hashlib.sha256(source.encode("utf-8")).hexdigest()
    if actual != SOURCE_HASHES[name]:
        raise ValueError(f"{name}: expected pinned {REVISION} source; got sha256 {actual}")


def patched_config(source):
    verify_source("modules/config.py", source)
    if source.count(ORIGINAL) != 1:
        raise ValueError("Expected exactly one upstream minimum-seeding-time validator")
    patched = source.replace(ORIGINAL, REPLACEMENT, 1)
    compile(patched, "modules/config.py", "exec")
    return patched


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_root", type=Path)
    root = parser.parse_args().source_root
    sources = {name: (root / name).read_bytes().decode("utf-8") for name in SOURCE_HASHES}
    for name, source in sources.items():
        verify_source(name, source)
    (root / "modules/config.py").write_bytes(patched_config(sources["modules/config.py"]).encode("utf-8"))
    print("Applied inactivity-only validation exception; runtime cleanup is unchanged")


if __name__ == "__main__":
    main()
