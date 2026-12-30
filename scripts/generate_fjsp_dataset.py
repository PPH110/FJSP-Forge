#!/usr/bin/env python3
"""FJSP shortcut. Production defaults live only in generators/FJSP/Generator.py."""
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from scripts.generate import main

if __name__ == "__main__":
    main(family="FJSP")
