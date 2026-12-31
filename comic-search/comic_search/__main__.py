"""Allow running `python -m comic_search search ...` directly."""
from .interfaces.cli import main

if __name__ == "__main__":
    raise SystemExit(main())
