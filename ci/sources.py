"""Download official PDFs and the Google News feed."""
import email.utils
import hashlib
import io
import json
import re
import socket
import time
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

from pypdf import PdfReader

from ci import CIError, save_json

UA = "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15"
PDF_CAP = 60 * 1024 * 1024
NEWS_CAP = 5 * 1024 * 1024
_state = {"first": True}


def load_brands(root):
    """Read brands.json and check every field."""
    path = Path(root) / "brands.json"
    try:
        brands = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise CIError("could not read brands.json: %s" % e)
    if not isinstance(brands, dict):
        raise CIError("brands.json must be an object of brands")
    for slug, b in brands.items():
        if not re.fullmatch(r"[a-z0-9-]+", slug):
            raise CIError('brand "%s": the name must use a-z, 0-9 and "-" only' % slug)
        if not isinstance(b, dict):
            raise CIError('brand "%s" must be an object' % slug)
        for field in ("name", "group", "query", "documents"):
            if not b.get(field):
                raise CIError('brand "%s": "%s" is missing or empty' % (slug, field))
        if not isinstance(b["documents"], list):
            raise CIError('brand "%s": "documents" must be a list' % slug)
        for i, d in enumerate(b["documents"], 1):
            if not isinstance(d, dict):
                raise CIError('brand "%s": document %d must be an object' % (slug, i))
            for field in ("title", "url", "date", "scope"):
                if not d.get(field):
                    raise CIError('brand "%s": document %d lacks "%s"' % (slug, i, field))
            if not str(d["url"]).startswith("https://"):
                raise CIError('brand "%s": document %d "url" must start with https://' % (slug, i))
            if d["scope"] not in ("brand", "group"):
                raise CIError('brand "%s": document %d "scope" must be "brand" or "group"' % (slug, i))
    return brands


class _NoHttpRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if not newurl.lower().startswith("https://"):
            raise CIError("%s redirected to a non-https address; refused" % req.full_url)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def http_get(url, cap, headers=None):
    """GET over https only. Returns (status, body, headers); 304 gives an empty body."""
    if not url.lower().startswith("https://"):
        raise CIError("%s is not an https address; refused" % url)
    if not _state["first"]:
        time.sleep(1)
    _state["first"] = False
    req = urllib.request.Request(url, headers=dict({"User-Agent": UA}, **(headers or {})))
    opener = urllib.request.build_opener(_NoHttpRedirect)
    try:
        with opener.open(req, timeout=60) as r:
            body = r.read(cap + 1)
            if len(body) > cap:
                raise CIError("%s is larger than the %d MB limit" % (url, cap // (1024 * 1024)))
            return r.status, body, dict(r.headers)
    except urllib.error.HTTPError as e:
        if e.code == 304:
            return 304, b"", dict(e.headers)
        raise CIError("could not download %s: HTTP %s" % (url, e.code))
    except CIError:
        raise
    except Exception as e:  # includes http.client errors such as IncompleteRead
        raise CIError("could not download %s: %s" % (url, getattr(e, "reason", e)))


def _clean(text):
    """Remove NUL and other control characters (not line breaks or tabs)."""
    return re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]", "", text)


def pdf_pages(data):
    """One text string per page. Empty-password encryption is opened."""
    try:
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted and not reader.decrypt(""):
            raise CIError("could not read the PDF: it is password protected")
        return [_clean(p.extract_text() or "") for p in reader.pages]
    except CIError:
        raise
    except Exception as e:
        raise CIError("could not read the PDF: %s" % e)


def _now():
    return datetime.now(timezone.utc).replace(microsecond=0)


def _load_index(path):
    try:
        idx = json.loads(path.read_text(encoding="utf-8"))
        return idx if isinstance(idx, dict) else {}
    except (OSError, ValueError):
        return {}


def get_document(doc, doc_id, root):
    """Download (or re-check) one PDF and return it with its page texts."""
    cache = Path(root) / "data" / "cache"
    index_path = cache / "index.json"
    index = _load_index(index_path)
    entry = index.get(doc["url"])
    cached_pdf = cache / (entry["sha256"] + ".pdf") if entry and entry.get("sha256") else None
    have = bool(cached_pdf and cached_pdf.exists())
    headers = {}
    if have:
        if entry.get("etag"):
            headers["If-None-Match"] = entry["etag"]
        if entry.get("last_modified"):
            headers["If-Modified-Since"] = entry["last_modified"]
    note, sha, pages = None, None, None
    try:
        status, body, resp = http_get(doc["url"], PDF_CAP, headers)
        if status == 304 and have:
            sha = entry["sha256"]
        else:
            if b"%PDF" not in body[:1024]:
                raise CIError("%s is not a PDF" % doc["url"])
            sha = hashlib.sha256(body).hexdigest()
            low = {k.lower(): v for k, v in resp.items()}
            pages = pdf_pages(body)
            cache.mkdir(parents=True, exist_ok=True)
            (cache / (sha + ".pdf")).write_bytes(body)
            save_json(cache / (sha + ".pages.json"), pages)
            index[doc["url"]] = {"sha256": sha, "etag": low.get("etag"),
                                 "last_modified": low.get("last-modified"),
                                 "fetched_at": _now().isoformat()}
            save_json(index_path, index)
    except CIError:
        if not have:
            raise
        sha = entry["sha256"]
        note = "could not re-check this document; used the copy downloaded on %s" % str(entry.get("fetched_at", "an earlier day"))[:10]
    if pages is None:
        pj = cache / (sha + ".pages.json")
        try:
            pages = json.loads(pj.read_text(encoding="utf-8"))
            if isinstance(pages, list):
                pages = [_clean(p) if isinstance(p, str) else p for p in pages]
        except (OSError, ValueError):
            pages = pdf_pages(cached_pdf.read_bytes())
            save_json(pj, pages)
    return {"id": doc_id, "title": doc["title"], "url": doc["url"], "date": doc["date"],
            "scope": doc["scope"], "sha256": sha, "note": note, "pages": pages}


def _norm_title(t):
    return re.sub(r"\s+", " ", t).strip().casefold()


def get_news(query, limit=25):
    """Headlines from the Google News RSS feed, newest first."""
    url = ("https://news.google.com/rss/search?q=" + urllib.request.quote(query)
           + "&hl=en-US&gl=US&ceid=US:en")
    _, body, _ = http_get(url, NEWS_CAP)
    head = body.upper()
    if b"<!DOCTYPE" in head or b"<!ENTITY" in head:
        raise CIError("the news feed contained a document type declaration; refused")
    try:
        root = ET.fromstring(body)
    except ET.ParseError as e:
        raise CIError("could not read the news feed: %s" % e)
    items, seen = [], set()
    for it in root.iter("item"):
        title = (it.findtext("title") or "").strip()
        outlet = (it.findtext("source") or "").strip()
        link = (it.findtext("link") or "").strip()
        if outlet and title.endswith(" - " + outlet):
            title = title[:-len(outlet) - 3].strip()
        elif not outlet and " - " in title:
            title, outlet = [s.strip() for s in title.rsplit(" - ", 1)]
        try:
            dt = email.utils.parsedate_to_datetime((it.findtext("pubDate") or "").strip())
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            date = dt.astimezone(timezone.utc).strftime("%Y-%m-%d")
        except (TypeError, ValueError, IndexError):
            continue
        if not title or not link.startswith("https://"):
            continue
        key = (_norm_title(title), outlet.casefold())
        if key in seen:
            continue
        seen.add(key)
        items.append({"title": title, "outlet": outlet, "date": date, "link": link})
    items.sort(key=lambda x: x["date"], reverse=True)
    items = items[:limit]
    for i, x in enumerate(items, 1):
        x["id"] = "n%d" % i
    return [dict(id=x["id"], title=x["title"], outlet=x["outlet"], date=x["date"], link=x["link"]) for x in items]


def gather(brand, root):
    """Documents (a failure raises) and headlines (a failure is recorded)."""
    docs = [get_document(d, "d%d" % i, root) for i, d in enumerate(brand["documents"], 1)]
    news, err = [], None
    try:
        news = get_news(brand["query"])
    except CIError as e:
        err = str(e)
    return {"taken_at": _now().isoformat(), "documents": docs, "news": news, "news_error": err}
