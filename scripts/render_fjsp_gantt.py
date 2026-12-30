#!/usr/bin/env python3
"""Render a validated FJSP schedule as a standalone SVG."""

from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from fjsp_forge.common.visuals import fjsp_svg, gantt_main


if __name__ == "__main__":
    gantt_main(fjsp_svg)
