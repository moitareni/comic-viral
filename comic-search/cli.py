#!/usr/bin/env python3
"""Launcher for comic-search: python comic-search/cli.py search <query> | download <link> | cache status"""
from comic_search.interfaces.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
