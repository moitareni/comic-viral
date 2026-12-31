#!/usr/bin/env python3
"""Canonical comic metadata enricher (100% free, zero-key, commercial-safe).

Layers:
  1) Offline: ComicInfo.xml embedded inside .cbz/.zip archives or local issue dirs.
  2) Online (zero-key): Wikipedia REST API (en -> pt) + Wikidata claims (author/illustrator/publisher/year).

Never depends on Metron or ComicVine.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import urllib.parse
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common.config import resolve_project_dir, slugify
from common.logging_utils import get_logger
from common.schemas import DossierFile, IssueSpec, load_json_model, save_json_model

USER_AGENT = "ComicViral/2.0 (comic metadata enricher)"


def _split_people(value: str | None) -> list[str]:
    if not value:
        return []
    return [p.strip() for p in re.split(r"[,;/]", value) if p.strip()]


def parse_comicinfo_xml(xml_bytes: bytes) -> dict:
    """Parse ComicRack ComicInfo.xml bytes into a normalized dict."""
    root = ET.fromstring(xml_bytes)

    def _txt(tag: str) -> str:
        el = root.find(tag)
        return el.text.strip() if (el is not None and el.text) else ""

    artists = list(dict.fromkeys(_split_people(_txt("Penciller")) + _split_people(_txt("Inker")) + _split_people(_txt("CoverArtist"))))
    return {
        "title": _txt("Title"),
        "series": _txt("Series"),
        "number": _txt("Number"),
        "year": _txt("Year") or None,
        "publisher": _txt("Publisher") or None,
        "writers": _split_people(_txt("Writer")),
        "artists": artists,
        "synopsis": _txt("Summary"),
    }


def find_comicinfo_for_issue(issue: IssueSpec, project_dir: Path) -> dict | None:
    """Look for ComicInfo.xml in local_path or ingested raw_comics/<id>/."""
    search_roots: list[Path] = [project_dir / "raw_comics" / slugify(issue.issue_id)]
    if issue.local_path:
        lp = Path(issue.local_path)
        if lp.exists():
            search_roots.insert(0, lp)

    for root in search_roots:
        if root.is_file() and root.suffix.lower() in {".cbz", ".zip"}:
            try:
                with zipfile.ZipFile(root) as zf:
                    for name in zf.namelist():
                        if Path(name).name.lower() == "comicinfo.xml":
                            return parse_comicinfo_xml(zf.read(name))
            except (zipfile.BadZipFile, ET.ParseError, OSError):
                continue
        elif root.is_dir():
            for xml_p in root.rglob("ComicInfo.xml"):
                try:
                    return parse_comicinfo_xml(xml_p.read_bytes())
                except (ET.ParseError, OSError):
                    continue
            for arch in root.rglob("*.cbz"):
                try:
                    with zipfile.ZipFile(arch) as zf:
                        for name in zf.namelist():
                            if Path(name).name.lower() == "comicinfo.xml":
                                return parse_comicinfo_xml(zf.read(name))
                except (zipfile.BadZipFile, ET.ParseError, OSError):
                    continue
    return None


def write_comicinfo_xml(issue: IssueSpec, dest: Path) -> Path:
    """Serialize an IssueSpec into a standard UTF-8 ComicInfo.xml file."""
    root = ET.Element("ComicInfo")
    fields = {
        "Title": issue.title,
        "Series": re.sub(r"\s*#\d+.*$", "", issue.title).strip() or issue.title,
        "Year": issue.year or "",
        "Publisher": issue.publisher or "",
        "Writer": ", ".join(issue.writers),
        "Penciller": ", ".join(issue.artists),
        "Summary": issue.synopsis,
    }
    for tag, value in fields.items():
        if value:
            elem = ET.SubElement(root, tag)
            elem.text = str(value)
    tree = ET.ElementTree(root)
    ET.indent(tree, space="  ")
    dest.parent.mkdir(parents=True, exist_ok=True)
    xml_str = ET.tostring(root, encoding="utf-8", xml_declaration=True).decode("utf-8")
    dest.write_text(xml_str + "\n", encoding="utf-8")
    return dest


def _extract_year(text: str) -> str | None:
    m = re.search(r"\b((?:19|20)\d{2})\b", text or "")
    return m.group(1) if m else None


def _fetch_wikidata_claims(client: httpx.Client, qid: str) -> dict:
    """Fetch writer (P50/P58), artist (P110), publisher (P123), year (P577) from Wikidata."""
    out: dict = {"writers": [], "artists": [], "publisher": None, "year": None}
    try:
        r = client.get(
            "https://www.wikidata.org/w/api.php",
            params={"action": "wbgetentities", "ids": qid, "props": "claims", "format": "json"},
        )
        r.raise_for_status()
        claims = (r.json().get("entities", {}).get(qid, {}).get("claims") or {})
    except Exception:
        return out

    def _entity_ids(prop: str) -> list[str]:
        ids: list[str] = []
        for stmt in claims.get(prop, [])[:4]:
            val = stmt.get("mainsnak", {}).get("datavalue", {}).get("value", {})
            if isinstance(val, dict) and val.get("id"):
                ids.append(val["id"])
        return ids

    w_ids = list(dict.fromkeys(_entity_ids("P50") + _entity_ids("P58")))
    a_ids = _entity_ids("P110")
    p_ids = _entity_ids("P123")
    all_ids = list(dict.fromkeys(w_ids + a_ids + p_ids))

    # Publication date (P577)
    for stmt in claims.get("P577", [])[:1]:
        tval = stmt.get("mainsnak", {}).get("datavalue", {}).get("value", {})
        if isinstance(tval, dict) and tval.get("time"):
            m = re.search(r"\+?((?:19|20)\d{2})", tval["time"])
            if m:
                out["year"] = m.group(1)

    if not all_ids:
        return out

    try:
        rl = client.get(
            "https://www.wikidata.org/w/api.php",
            params={
                "action": "wbgetentities",
                "ids": "|".join(all_ids),
                "props": "labels",
                "languages": "en|pt",
                "format": "json",
            },
        )
        rl.raise_for_status()
        ents = rl.json().get("entities") or {}
    except Exception:
        return out

    def _label(eid: str) -> str:
        lbls = ents.get(eid, {}).get("labels") or {}
        return (lbls.get("en") or lbls.get("pt") or {}).get("value", "")

    out["writers"] = [lbl for eid in w_ids if (lbl := _label(eid))]
    out["artists"] = [lbl for eid in a_ids if (lbl := _label(eid))]
    if p_ids:
        pub_lbl = _label(p_ids[0])
        if pub_lbl:
            out["publisher"] = pub_lbl
    return out


def _is_relevant_wiki_hit(query: str, title: str, extract: str) -> bool:
    q_tokens = {t for t in re.findall(r"[a-z0-9]+", query.lower()) if len(t) >= 3 and t not in {"the", "and", "dos", "das", "com", "para"}}
    t_tokens = set(re.findall(r"[a-z0-9]+", title.lower()))
    if not q_tokens:
        return True
    overlap = len(q_tokens & t_tokens) / float(len(q_tokens))
    # Require strong title match OR comic context in extract alongside at least one key token
    hay = (title + " " + extract).lower()
    is_comic_ctx = any(k in hay for k in ("comic", "quadrinho", "banda desenhada", "marvel", "dc ", "minissérie", "miniseries", "super-herói", "superhero"))
    if overlap >= 0.6 and is_comic_ctx:
        return True
    if overlap >= 0.8:
        return True
    return False


def fetch_wikipedia_metadata(
    query: str,
    cache_dir: Path | None = None,
    *,
    langs: tuple[str, ...] = ("en", "pt"),
    client: httpx.Client | None = None,
) -> dict | None:
    """Query Wikipedia REST API (en -> pt) + Wikidata without any API key."""
    clean_q = re.sub(r"\s*\([^)]*\)", "", query).strip()
    clean_q = re.sub(r"\s*#\d+.*$", "", clean_q).strip() or query
    cache_file = cache_dir / f"wiki_{slugify(clean_q)}.json" if cache_dir else None
    if cache_file and cache_file.is_file():
        try:
            return json.loads(cache_file.read_text(encoding="utf-8"))
        except Exception:
            pass

    owns_client = client is None
    http = client or httpx.Client(timeout=15.0, headers={"User-Agent": USER_AGENT}, follow_redirects=True)
    try:
        for lang in langs:
            search_url = f"https://{lang}.wikipedia.org/w/api.php"
            try:
                sr = http.get(
                    search_url,
                    params={
                        "action": "query",
                        "list": "search",
                        "srsearch": f"{clean_q} comic",
                        "srlimit": 3,
                        "format": "json",
                    },
                )
                sr.raise_for_status()
                hits = sr.json().get("query", {}).get("search") or []
            except Exception:
                continue

            if not hits:
                try:
                    sr2 = http.get(
                        search_url,
                        params={
                            "action": "query",
                            "list": "search",
                            "srsearch": clean_q,
                            "srlimit": 3,
                            "format": "json",
                        },
                    )
                    sr2.raise_for_status()
                    hits = sr2.json().get("query", {}).get("search") or []
                except Exception:
                    continue

            if not hits:
                continue

            page_title = hits[0]["title"]
            enc = urllib.parse.quote(page_title.replace(" ", "_"), safe="")
            try:
                sum_resp = http.get(f"https://{lang}.wikipedia.org/api/rest_v1/page/summary/{enc}")
                sum_resp.raise_for_status()
                summary = sum_resp.json()
            except Exception:
                continue

            extract = str(summary.get("extract") or "").strip()
            resolved_title = str(summary.get("title") or page_title)
            if not extract or not _is_relevant_wiki_hit(clean_q, resolved_title, extract):
                continue

            result: dict = {
                "title": resolved_title,
                "synopsis": extract,
                "year": _extract_year(extract),
                "publisher": None,
                "writers": [],
                "artists": [],
                "source_url": summary.get("content_urls", {}).get("desktop", {}).get("page"),
                "metadata_source": f"wikipedia:{lang}",
            }

            qid = summary.get("wikibase_item")
            if qid:
                wd = _fetch_wikidata_claims(http, qid)
                if wd.get("writers"):
                    result["writers"] = wd["writers"]
                if wd.get("artists"):
                    result["artists"] = wd["artists"]
                if wd.get("publisher"):
                    result["publisher"] = wd["publisher"]
                if wd.get("year") and not result["year"]:
                    result["year"] = wd["year"]
                if wd.get("writers") or wd.get("artists") or wd.get("publisher"):
                    result["metadata_source"] = f"wikipedia:{lang}+wikidata"

            if cache_file:
                cache_file.parent.mkdir(parents=True, exist_ok=True)
                cache_file.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            return result
        return None
    finally:
        if owns_client:
            http.close()


def enrich_issue(issue: IssueSpec, project_dir: Path, logger, *, force: bool = False) -> bool:
    changed = False
    xml_meta = find_comicinfo_for_issue(issue, project_dir)
    if xml_meta:
        logger.info("Found ComicInfo.xml for %s", issue.issue_id)
        for field in ("year", "publisher", "synopsis"):
            if xml_meta.get(field) and (force or not getattr(issue, field)):
                setattr(issue, field, xml_meta[field])
                changed = True
        for list_field in ("writers", "artists"):
            if xml_meta.get(list_field) and (force or not getattr(issue, list_field)):
                setattr(issue, list_field, xml_meta[list_field])
                changed = True
        if force or not issue.metadata_source:
            issue.metadata_source = "comicinfo.xml"
            changed = True

    needs_online = force or not issue.synopsis or not issue.writers or not issue.publisher
    if needs_online:
        query = issue.title or issue.query
        cache_dir = project_dir / "cache" / "metadata"
        wiki = fetch_wikipedia_metadata(query, cache_dir=cache_dir)
        if wiki:
            logger.info("Enriched metadata via %s for %s (%s)", wiki["metadata_source"], issue.issue_id, wiki["title"])
            if wiki.get("year") and (force or not issue.year):
                issue.year = wiki["year"]
                changed = True
            if wiki.get("publisher") and (force or not issue.publisher):
                issue.publisher = wiki["publisher"]
                changed = True
            if wiki.get("synopsis") and (force or not issue.synopsis):
                issue.synopsis = wiki["synopsis"][:600]
                changed = True
            if wiki.get("writers") and (force or not issue.writers):
                issue.writers = wiki["writers"]
                changed = True
            if wiki.get("artists") and (force or not issue.artists):
                issue.artists = wiki["artists"]
                changed = True
            if force or not issue.metadata_source:
                issue.metadata_source = wiki["metadata_source"]
                changed = True
    return changed


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Enrich 01_dossier.json via offline ComicInfo.xml + Wikipedia/Wikidata REST (zero-key)."
    )
    parser.add_argument("--project", required=True, help="Project slug or directory path")
    parser.add_argument("--dossier", help="Custom path to 01_dossier.json")
    parser.add_argument("--write-comicinfo", action="store_true", help="Write standard ComicInfo.xml into raw_comics/<id>/")
    parser.add_argument("--force", action="store_true", help="Overwrite existing metadata fields")
    parser.add_argument("--verbose", action="store_true")
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    logger = get_logger("metadata_enricher", args.verbose)
    try:
        project_dir = resolve_project_dir(args.project)
        dossier_path = Path(args.dossier) if args.dossier else project_dir / "01_dossier.json"
        if not dossier_path.is_file():
            logger.error("01_dossier.json not found at %s.", dossier_path)
            return 2

        dossier = load_json_model(dossier_path, DossierFile)
        any_changed = False
        for issue in dossier.issues:
            changed = enrich_issue(issue, project_dir, logger, force=args.force)
            any_changed = any_changed or changed
            if args.write_comicinfo:
                xml_dest = project_dir / "raw_comics" / slugify(issue.issue_id) / "ComicInfo.xml"
                write_comicinfo_xml(issue, xml_dest)
                logger.info("Saved ComicInfo.xml to %s", xml_dest)

        if any_changed:
            save_json_model(dossier_path, dossier)
            logger.info("Updated 01_dossier.json with canonical metadata.")
        else:
            logger.info("No metadata updates needed in 01_dossier.json.")
        return 0
    except Exception as exc:
        logger.error("%s", exc)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
