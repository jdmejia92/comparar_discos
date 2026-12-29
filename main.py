#!/usr/bin/env python3
"""Abre el comparador sin instalarlo: ``python main.py``. El arranque está en ``comparador/__main__.py``."""

import sys

from comparador.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
