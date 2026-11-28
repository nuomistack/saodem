#!/usr/bin/env python3
"""Shell wrapper entry: python3 run.py claude|codex [args...]"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from saodem.cli import main

if __name__ == '__main__':
    sys.exit(main())
