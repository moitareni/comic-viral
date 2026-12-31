"""Offline security tests for anti-ZipSlip extraction, atomic CBZ, and lossless PDF (img2pdf)."""
from __future__ import annotations

import sys
import zipfile
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from comic_search.domain.errors import UnsafeArchiveError
from comic_search.infrastructure.archives import (
    build_cbz,
    build_pdf,
    extract_archive,
    extract_zip_safe,
)


def _make_sample_jpg(path: Path, color=(200, 40, 40)) -> Path:
    img = Image.new("RGB", (64, 96), color)
    img.save(path, "JPEG", quality=90)
    return path


def test_extract_zip_safe_blocks_zip_slip_relative(tmp_path: Path) -> None:
    zip_path = tmp_path / "evil.cbz"
    dest = tmp_path / "out"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("../../escape.txt", "pwned")

    with pytest.raises(UnsafeArchiveError):
        extract_zip_safe(zip_path, dest)
    assert not (tmp_path.parent / "escape.txt").exists()


def test_extract_zip_safe_blocks_absolute_path(tmp_path: Path) -> None:
    zip_path = tmp_path / "abs.zip"
    dest = tmp_path / "out"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("/etc/passwd", "evil")

    with pytest.raises(UnsafeArchiveError):
        extract_zip_safe(zip_path, dest)


def test_extract_archive_returns_false_on_zip_slip(tmp_path: Path) -> None:
    zip_path = tmp_path / "bad.cbz"
    with zipfile.ZipFile(zip_path, "w") as zf:
        zf.writestr("../outside.txt", "nope")

    ok, msg = extract_archive(zip_path)
    assert ok is False
    assert "Zip Slip" in msg


def test_extract_valid_cbz_and_build_cbz_pdf(tmp_path: Path) -> None:
    p1 = _make_sample_jpg(tmp_path / "01.jpg", (180, 20, 20))
    p2 = _make_sample_jpg(tmp_path / "02.jpg", (20, 100, 200))

    cbz = build_cbz([p1, p2], tmp_path / "issue.cbz")
    assert cbz.is_file() and cbz.stat().st_size > 100

    out_dir = tmp_path / "extracted"
    extracted = extract_zip_safe(cbz, out_dir)
    assert len(extracted) == 2
    assert {p.name for p in extracted} == {"01.jpg", "02.jpg"}

    pdf = tmp_path / "issue.pdf"
    assert build_pdf([p1, p2], pdf) is True
    assert pdf.is_file() and pdf.read_bytes()[:4] == b"%PDF"
