#!/usr/bin/env python3
"""Thin wrapper: run the catalog renderer from the repo (all logic lives in mode-default/catalog_render.py).

    python3 tools/catalog_view.py [--live|--demo|--mode MODE] [--claude-dir DIR] [--lang ko|en] [--html [OUT]] [--open]
"""
import os
import sys

SKILL = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "templates", "basic", ".claude", "skills", "mode-default"))
sys.path.insert(0, SKILL)
import catalog_render as cr  # noqa: E402

main = cr.main

if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass
    sys.exit(main())
