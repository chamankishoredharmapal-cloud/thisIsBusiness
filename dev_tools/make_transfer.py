"""DEVELOPMENT PC ONLY: build the Nearby-Share delivery folder  <project>\\vyaparDOC-TRANSFER\\
Same allow-list and privacy scan as build_release.py, plus COMMANDS.md and NEW_PC_SETUP.md. Writes NO zip and never
touches release\\ (the accepted production ZIP stays as it is)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import build_release as br  # noqa: E402

br.DST = os.path.join(br.SRC, "vyaparDOC-TRANSFER")
br.INCLUDE = br.INCLUDE + ["COMMANDS.md", "NEW_PC_SETUP.md", "README_FIRST.txt"]
# third-party library extras not used at run time: comtypes' own test suite and its cache-clearing tool
br.EXCLUDE = br.EXCLUDE + ["automation/vendor/comtypes/test/*", "automation/vendor/bin/*"]


def main():
    n = br.build()
    hits = br.scan()
    for r, why in hits:
        print(f"PRIVATE DATA  {r}: {why}")
    if hits:
        print(f"\nTRANSFER FOLDER REJECTED: {len(hits)} finding(s)")
        sys.exit(1)
    size = sum(os.path.getsize(os.path.join(b, f)) for b, _, fs in os.walk(br.DST) for f in fs)
    print(f"transfer folder: {br.DST}  ({n} files, {size / 1e6:.2f} MB)\nprivacy scan: clean")


if __name__ == "__main__":
    main()
