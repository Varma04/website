"""Verify the actual site bytes returned by a running HTTP server."""
import argparse
from pathlib import Path
from urllib.request import urlopen


def check(base, root):
    for endpoint, filename in [("/", "index.html"), ("/images/github3.jpg", "images/github3.jpg")]:
        expected = (root / filename).read_bytes()
        if not expected:
            raise ValueError(f"Empty source file: {filename}")
        with urlopen(base.rstrip("/") + endpoint, timeout=8) as response:
            if response.status != 200 or response.read(len(expected) + 1) != expected:
                raise ValueError(f"Content mismatch at {endpoint}")
        print(f"PASS {endpoint} ({len(expected)} bytes)")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("base")
    parser.add_argument("root", type=Path)
    args = parser.parse_args()
    check(args.base, args.root)
