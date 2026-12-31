"""Safe archive extraction (anti-ZipSlip), atomic CBZ creation, and lossless PDF via img2pdf."""
from __future__ import annotations

import os
import shutil
import subprocess
import zipfile
from pathlib import Path

from ..domain.errors import UnsafeArchiveError


def find_7z() -> str | None:
    """Locate the 7z executable without hardcoded user paths."""
    env_bin = os.environ.get("SEVEN_ZIP_BIN", "").strip()
    if env_bin and Path(env_bin).is_file():
        return env_bin
    found = shutil.which("7z")
    if found:
        return found
    candidates = [
        Path.home() / "scoop" / "shims" / "7z.exe",
        Path(r"C:\Program Files\7-Zip\7z.exe"),
        Path(r"C:\Program Files (x86)\7-Zip\7z.exe"),
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def archive_signature(path: Path) -> str:
    with path.open("rb") as fh:
        return fh.read(4).hex().upper()


def extract_zip_safe(zip_path: Path, dest: Path) -> list[Path]:
    """Extract a zip/cbz archive while validating every entry against Zip Slip."""
    dest_resolved = dest.resolve()
    dest_resolved.mkdir(parents=True, exist_ok=True)
    extracted: list[Path] = []

    with zipfile.ZipFile(zip_path) as zf:
        for info in zf.infolist():
            member = info.filename.replace("\\", "/")
            # Reject absolute paths or Windows drive-letter paths (e.g. C:/...)
            if member.startswith("/") or (len(member) >= 2 and member[1] == ":"):
                raise UnsafeArchiveError(
                    f"Zip Slip blocked (absolute path): {info.filename}"
                )
            target = (dest_resolved / member).resolve()
            if target != dest_resolved and dest_resolved not in target.parents:
                raise UnsafeArchiveError(
                    f"Zip Slip blocked (directory escape): {info.filename}"
                )
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            with zf.open(info, "r") as src, target.open("wb") as out:
                shutil.copyfileobj(src, out, length=1024 * 1024)
            extracted.append(target)

    return extracted


def extract_archive(path: Path) -> tuple[bool, str]:
    """Extract `path` into its parent directory. Returns (ok, message)."""
    dest = path.parent
    sig = archive_signature(path)
    if sig.startswith("504B"):  # PK: zip/cbz
        try:
            extract_zip_safe(path, dest)
            return True, "zip/cbz extracted (anti-ZipSlip)"
        except UnsafeArchiveError as exc:
            return False, str(exc)
        except (zipfile.BadZipFile, OSError) as exc:
            return False, f"failed to extract zip/cbz ({exc})"
    if sig == "52617221":  # Rar!
        seven_zip = find_7z()
        if not seven_zip:
            return False, "7-Zip not found for RAR extraction"
        proc = subprocess.run(
            [seven_zip, "x", str(path), f"-o{dest}", "-y"],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            return False, f"7-Zip failed to extract RAR ({proc.returncode})"
        return True, "RAR extracted"
    return False, "file is neither zip/cbz nor RAR; kept as-is"


def build_cbz(pages: list[Path], cbz_path: Path) -> Path:
    """Atomically bundle pages into a `.cbz` archive (.part -> .cbz)."""
    cbz_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = cbz_path.with_suffix(cbz_path.suffix + ".part")
    with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as zf:
        for page in pages:
            zf.write(page, arcname=page.name)
    tmp.replace(cbz_path)
    return cbz_path


def build_pdf(pages: list[Path], pdf_path: Path) -> bool:
    """Build a lossless, low-RAM PDF via img2pdf (with Pillow fallback)."""
    if not pages:
        return False
    pdf_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = pdf_path.with_suffix(pdf_path.suffix + ".part")

    # Preferred path: img2pdf (no JPEG re-encoding)
    try:
        import img2pdf  # type: ignore

        pdf_bytes = img2pdf.convert([str(p) for p in pages])
        tmp.write_bytes(pdf_bytes)
        tmp.replace(pdf_path)
        return True
    except Exception:
        tmp.unlink(missing_ok=True)

    # Fallback: Pillow (handles PNG alpha, WebP, GIF, etc.)
    try:
        from PIL import Image
    except ImportError:
        return False

    images = []
    try:
        for p in pages:
            with Image.open(p) as im:
                images.append(im.convert("RGB").copy())
        if not images:
            return False
        images[0].save(
            tmp,
            format="PDF",
            save_all=True,
            append_images=images[1:],
            resolution=200,
        )
        tmp.replace(pdf_path)
        return True
    finally:
        for img in images:
            img.close()
