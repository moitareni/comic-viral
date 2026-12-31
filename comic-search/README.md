# `comic-search`

Async comic search and download engine for **Internet Archive (`archive.org`)**, built with a lightweight hexagonal architecture (**Ports & Adapters**), **HTTP/2 multiplexing**, **SQLite caching**, **HTTP `Range` resume**, and **MD5 verification**.

Use it through the CLI (`cli.py` or `python -m comic_search`) or import `SearchService` / `DownloadService` directly from Python.

---

## Architecture

![comic-search hexagonal architecture](docs/diagrams/hexagonal-architecture.svg)

### Search & Cache Flow

![comic-search search and cache sequence](docs/diagrams/search-cache-sequence.svg)

---

## Key Features

| Feature | Implementation | Benefit |
| :--- | :--- | :--- |
| **HTTP/2 + Connection Pooling** | `httpx.AsyncClient(http2=True)` + `h2` | Reuses connections cleanly across metadata and file requests |
| **SQLite WAL Cache** | `comic-search/.cache/comic_search_cache.db` | Caches recent searches (15 min TTL) for instant repeat lookups |
| **HTTP `Range` Resume** | `.part` streaming -> HTTP `206` append -> atomic replace | Resumes interrupted comic downloads from the last byte |
| **MD5 Integrity Check** | Verified against Internet Archive metadata | Deletes and flags corrupted downloads automatically |
| **Circuit Breaker & Rate Limit** | Per-host cooldown + `0.25s` courtesy delay on `archive.org` | Avoids hammering the server and fails fast during outages |
| **Anti-ZipSlip Extraction** | `extract_zip_safe()` validates every archive member | Blocks path traversal (`../../`) inside external `.cbz`/`.zip` files |
| **Lossless PDF Builder** | `img2pdf` (Pillow fallback) | Builds PDFs with low memory usage and no JPEG re-encoding |

---

## Installation & Usage

```powershell
python -m pip install -e "./comic-search[pdf,dev]"
```

### CLI Commands

```powershell
# Search Internet Archive (with bilingual EN<->PT alias expansion and SQLite cache)
python comic-search/cli.py search "Amazing Spider-Man" --limit 5

# Bypass local cache or disable alias expansion
python comic-search/cli.py search Batman --no-cache
python comic-search/cli.py search Batman --no-expand

# Output structured JSON v2
python comic-search/cli.py search Planetary --json

# Download by Internet Archive URL or identifier
python comic-search/cli.py download "https://archive.org/details/<identifier>"

# Inspect or clear the local SQLite cache
python comic-search/cli.py cache status
python comic-search/cli.py cache clear

# Also works as a Python module
python -m comic_search search Planetary --limit 3
```

### Python SDK

```python
from pathlib import Path
from comic_search import DownloadOptions, create_default_download_service, create_default_search_service

search_svc = create_default_search_service()
res = search_svc.search_sync("Spider-Man", limit=5)
print(res.ranked_items[0].title, res.ranked_items[0].score)

dl_svc = create_default_download_service()
receipt = dl_svc.download_sync(
    res.ranked_items[0].link,
    DownloadOptions(output_root=Path("./comic-search/downloads")),
)
print(receipt.to_dict())
```

---

## JSON v2 Contract

- `search --json` returns: `schema_version: 2`, `query`, `ranking` (scored `0.25..1.0`), and `by_source.archive` (`display_name`, `count`, `elapsed_s`, `cached`, `queries`, `aliases`, `items`, `error`).
- `download --json` returns: `schema_version: 2`, `success`, `source_key`, `source`, `folder`, `files`, `warnings`, and `elapsed_s`.

---

## Offline Tests

```powershell
python -m pytest comic-search/tests -v
```
