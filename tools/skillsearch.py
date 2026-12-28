#!/usr/bin/env python3
"""skillsearch moved: it is SPI+N Dex now, its own repository (moonsoup/spi-n-dex), a subproduct of SPIndlebox.

This file only passes the call on, so whatever still calls the old place keeps working. It looks for SPI+N Dex in
  1. the folder named in $SPI_N_DEX,
  2. a folder spi-n-dex next to this repository,
  3. ~/Software/spi-n-dex.
Exit 3 when it is in none of them (1 and 2 are SPI+N Dex's own: not found, and bad usage).
"""
import os
import sys

BESIDE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), "spi-n-dex")


def find():
    for folder in (os.environ.get("SPI_N_DEX"), BESIDE, os.path.expanduser("~/Software/spi-n-dex")):
        tool = os.path.join(folder, "tools", "skillsearch.py") if folder else ""
        if os.path.isfile(tool):
            return tool
    return None


def main():
    tool = find()
    if not tool:
        print(f"skillsearch is SPI+N Dex now. Get it with: git clone https://github.com/moonsoup/spi-n-dex.git {BESIDE}",
              file=sys.stderr)
        return 3
    os.execv(sys.executable, [sys.executable, tool, *sys.argv[1:]])


if __name__ == "__main__":
    sys.exit(main())
