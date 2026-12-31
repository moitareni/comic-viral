"""Console presentation helpers: headers, cache tags, results, warnings, and errors."""
from __future__ import annotations

import sys
from pathlib import Path

from ..domain.models import Comic

_RESET = "\033[0m"
_BOLD = "\033[1m"
_DIM = "\033[2m"
_CYAN = "\033[36m"
_GREEN = "\033[32m"
_RED = "\033[31m"
_YELLOW = "\033[33m"


class ConsolePresenter:
    def __init__(self, stream=None, use_color: bool | None = None):
        self.stream = stream or sys.stdout
        if use_color is None:
            try:
                use_color = self.stream.isatty()
            except Exception:
                use_color = False
        self.use_color = use_color

    def _p(self, text: str = "") -> None:
        print(text, file=self.stream, flush=True)

    def _style(self, code: str, text: str) -> str:
        return f"{code}{text}{_RESET}" if self.use_color else text

    # -- Search --------------------------------------------------------------

    def search_header(self, term: str, source_names: list[str]) -> None:
        self._p()
        self._p(self._style(_BOLD + _CYAN, f"Comic Viral | searching {term!r}"))
        self._p(
            self._style(
                _DIM,
                f"Querying {len(source_names)} source(s) via async HTTP/2: "
                + ", ".join(source_names)
                + " ...",
            )
        )
        self._p()

    def source_ok(
        self,
        name: str,
        count: int,
        seconds: float,
        note: str | None = None,
        *,
        cached: bool = False,
    ) -> None:
        mark = self._style(_GREEN, "✓")
        tag = self._style(_CYAN, " [cache]") if cached else ""
        self._p(f"  {mark} {name}: {count} result(s) ({seconds:.2f}s){tag}")
        if note:
            self._p(self._style(_DIM, f"      ↳ {note}"))

    def source_failed(self, name: str, message: str, seconds: float) -> None:
        mark = self._style(_RED, "✗")
        self._p(f"  {mark} {name}: unavailable ({seconds:.2f}s)")
        self._p(self._style(_DIM, f"      → {message}"))

    def result_group(self, source_name: str, items: list[Comic]) -> None:
        self._p()
        self._p(self._style(_BOLD, f"■ {source_name}"))
        self._p(self._style(_DIM, "─" * (len(source_name) + 2)))
        if not items:
            self._p("  No results found on this source.")
            return
        for i, comic in enumerate(items, 1):
            year = comic.year or "n/a"
            self._p(
                f"  {i:>2}. {comic.title}  {_DIM if self.use_color else ''}"
                f"({year}){_RESET if self.use_color else ''}"
            )
            self._p(f"      {comic.link}")

    def search_summary(
        self, total: int, ok_sources: int, total_sources: int, failed: list[str]
    ) -> None:
        self._p()
        self._p("─" * 60)
        line = (
            f"Summary: {total} result(s) from {ok_sources} of "
            f"{total_sources} source(s)."
        )
        if failed:
            line += f" Failed source(s): {', '.join(failed)}."
        self._p(self._style(_BOLD, line))
        self._p('To download, run:  python comic-search/cli.py download "<link>"')

    # -- Download ------------------------------------------------------------

    def info(self, message: str) -> None:
        self._p(message)

    def step(self, message: str) -> None:
        self._p(f"  {message}")

    def warn(self, message: str) -> None:
        self._p(self._style(_YELLOW, f"  ! {message}"))

    def success(self, folder: Path, files: list[Path]) -> None:
        self._p()
        self._p(self._style(_GREEN, "✓ Download complete."))
        self._p(f"  Folder: {folder}")
        for f in files:
            try:
                size = f.stat().st_size / 1e6
                self._p(f"    - {f.name} ({size:.2f} MB)")
            except OSError:
                self._p(f"    - {f.name}")
        try:
            total = sum(1 for p in folder.rglob("*") if p.is_file())
            extra = total - len(files)
            if extra > 0:
                self._p(f"    + {extra} extracted file(s) in folder")
        except OSError:
            pass

    def error(self, message: str) -> None:
        self._p(self._style(_RED, f"✗ {message}"))
