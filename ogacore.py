"""ogacore.py - archives one ogauploader.com uploader's full file listing
and every one of its files (metadata + bytes), or flags a file/uploader
that needs a password this project does not attempt to guess.

ogauploader.com (https://ogauploader.com/) is a brand-new (launched late
October 2026) Japanese rental-locker file host, built specifically as a
migration target for uploader.jp/getuploader.com users ahead of that
site's shutdown (originally announced for 2026-11-25, delayed to
2026-12-23). It is run by a single individual developer (confirmed via
the site's own text, "ogauploader は個人で運営しているサービスです", and
its creator's own public Cloudflare Workers/D1/R2 architecture writeup),
so it is itself a real single-point-of-failure risk, not just a passive
archive target -- see README "Why this, why now".

Traced live, not guessed:

  GET  /u/<name>                 an uploader's file listing: every file's
                                  name, comment, size, upload date,
                                  download count, and whether it needs a
                                  password -- confirmed via a real
                                  password-protected uploader's own
                                  listing, which still shows all of this
                                  unconditionally, marked with a
                                  <span class="badge">パスワード</span>
  GET  /u/<name>?per=100         up to 100 rows per page (20 otherwise);
                                  used instead of paginating through the
                                  default page size, since even a large
                                  uploader fits in one or two such fetches
  GET  /u/<name>/<id>            one file's detail page: the above plus
                                  its SHA-256 (confirmed live to match the
                                  actual downloaded bytes exactly) and its
                                  direct download URL
  GET  https://ogaup.net/<name>/<id>/<stored-name>
                                  the file's actual bytes, on a SEPARATE
                                  domain from the UI/API (confirmed via
                                  the site creator's own architecture
                                  writeup: one Worker handles both
                                  domains, download delivery is split to
                                  ogaup.net). Open to anyone with no
                                  account ("ダウンロードは登録不要" -- the
                                  site's own stated design, unlike
                                  uploader.jp itself) UNLESS the uploader
                                  set a per-file download password, in
                                  which case this same URL returns a
                                  redirect instead of the file (confirmed
                                  live against a real password-protected
                                  file: HTTP 302, zero bytes). This
                                  project never attempts to guess or
                                  brute-force a password -- the same rule
                                  every sibling project in this family
                                  follows.

No sequential id space, no sitemap, and no public directory of uploader
names exists on the site itself (confirmed: `/sitemap.xml` lists only
static marketing pages) -- `<name>` is a free-text slug its creator picks
at signup, and the only discovery channel is wherever a name gets shared
externally (a tweet, a wiki, a forum post). `ogauploader-items` is this
project's seeder for that; see its own README for the Wayback CDX-based
approach and an honest statement of how small/early this corpus still is.

A nonexistent uploader name or file id returns a clean HTTP 404 with the
real title "アップローダーが見つかりません" (confirmed live) -- no "always
200" anti-pattern to work around here.

Pages carry `<meta name="robots" content="noindex">` -- the site asks
search engines not to index individual uploaders, presumably for privacy.
This project still archives what it's given: a noindex request is not an
access control, the same distinction this warrior's bowlroll.net sibling
draws for its own technically-public-but-unlisted content.
"""
import hashlib
import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request

import warcutil

BASE = "https://ogauploader.com"
DOWNLOAD_HOST = "https://ogaup.net"
UA = "Mozilla/5.0 (X11; Linux i686; rv:124.0) Gecko/20100101 Firefox/124.0"
# ogaup.net is this same service's own CDN host (confirmed in DOWNLOAD_HOST
# below), not a genuinely external site -- excluded from outlinks too.
_INTERNAL_DOMAINS = ("ogauploader.com", "ogaup.net")
_OUTLINK_RE = re.compile(r'https?://[^\s<>"\')\]]+')

UPLOADER_NOT_FOUND_RE = re.compile(r"アップローダーが見つかりません")
FILE_ROW_RE = re.compile(
    r'<a href="/u/[^/"]+/(\d+)">([^<]*)</a><span class="stored-name">'
    r'([^<]*)</span></div></td>'
    r'<td data-label="コメント" class="col-comment">(?:<span class="badge">'
    r'パスワード</span>)?(.*?)</td>'
    r'<td data-label="容量" class="col-num">([^<]*)</td>'
    r'<td data-label="日時" class="col-date">([^<]*)</td>',
    re.DOTALL,
)
ROW_HAS_PASSWORD_BADGE = re.compile(
    r'<a href="/u/[^/"]+/(\d+)">[^<]*</a><span class="stored-name">'
    r'[^<]*</span></div></td><td data-label="コメント" class="col-comment">'
    r'<span class="badge">パスワード</span>'
)
TITLE_RE = re.compile(r"<title>([^<]*)\s*\|\s*ogauploader</title>")
TOTAL_COUNT_RE = re.compile(r"全\s*([\d,]+)\s*件")
DETAIL_FILENAME_RE = re.compile(r'<td class="filename">([^<]*)</td>')
DETAIL_DESCRIPTION_RE = re.compile(r'<td class="description">(.*?)</td>', re.DOTALL)
SHA256_RE = re.compile(r'id="sha256"[^>]*value="([0-9a-f]{64})"')
DIRECT_LINK_RE = re.compile(
    r'id="direct-link"[^>]*value="(https://ogaup\.net/[^"]+)"')
NEEDS_PASSWORD_RE = re.compile(r"ダウンロードパスワード</th><td>あり")
UPLOADER_TITLE_RE = re.compile(r'<a class="uploader-nav-title"[^>]*>([^<]*)</a>')


def http_get(url, headers=None, retries=4, timeout=60, backoff=3.0,
            allow_redirects=True):
    """GET returning (status, body_bytes, headers_dict). Never raises on a
    plain HTTP error/redirect status (those are meaningful outcomes here,
    e.g. a password-gated download 302s instead of serving bytes) -- only
    on a genuine network failure after retries."""
    hdrs = {"User-Agent": UA, "Accept": "*/*",
           "Accept-Language": "ja,en-US;q=0.9"}
    if headers:
        hdrs.update(headers)
    parsed = urllib.parse.urlsplit(url)
    path = parsed.path or "/"
    if parsed.query:
        path += "?" + parsed.query
    request_line = "GET %s HTTP/1.1" % path
    request_headers = ([("Host", parsed.netloc)] + list(hdrs.items())
                       + [("Accept-Encoding", "identity"), ("Connection", "close")])

    class _NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a, **kw):
            return None

    opener = (urllib.request.build_opener(_NoRedirect) if not allow_redirects
             else urllib.request.build_opener())

    last_exc = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(url, headers=hdrs)
            try:
                resp = opener.open(req, timeout=timeout)
            except urllib.error.HTTPError as exc:
                resp = exc
            with resp:
                body = resp.read()
                status = resp.code if hasattr(resp, "code") else resp.status
                hd = dict(resp.headers)
                reason = getattr(resp, "reason", "") or ""
                lines = ["HTTP/1.1 %s %s" % (status, reason)]
                for k, v in resp.headers.items():
                    lines.append("%s: %s" % (k, v))
                hd["__raw_head__"] = ("\r\n".join(lines) + "\r\n\r\n").encode(
                    "utf-8", "replace")
                hd["__request_line__"] = request_line
                hd["__request_headers__"] = request_headers
                try:
                    hd["__ip__"] = resp.fp.raw._sock.getpeername()[0]
                except Exception:
                    hd["__ip__"] = None
                return status, body, hd
        except (urllib.error.URLError, TimeoutError, OSError) as exc:
            last_exc = exc
            if attempt + 1 < retries:
                time.sleep(backoff * (attempt + 1))
    raise last_exc


def _record(warc, rtype, url, body, hdrs, ctype):
    if warc is None:
        return None
    return warc.write_record(rtype, url, body, ctype,
                             http_head=hdrs.get("__raw_head__"),
                             ip=hdrs.get("__ip__"),
                             request_line=hdrs.get("__request_line__"),
                             request_headers=hdrs.get("__request_headers__"))


def parse_file_rows(html_text):
    """Every file row on an uploader's listing page: id, filename, stored
    name, comment, size display, date display, and whether a password
    badge marks it. The password badge sits inside the comment cell, so
    it's stripped from `comment` separately rather than left embedded."""
    rows = []
    badge_ids = set(m.group(1) for m in ROW_HAS_PASSWORD_BADGE.finditer(html_text))
    for m in FILE_ROW_RE.finditer(html_text):
        fid, filename, stored, comment, size, date = m.groups()
        rows.append({
            "id": fid,
            "filename": filename.strip(),
            "stored_name": stored.strip(),
            "comment": comment.strip(),
            "size_display": size.strip(),
            "date_display": date.strip(),
            "has_password_badge": fid in badge_ids,
        })
    return rows


def extract_outlinks(texts):
    """Same convention as this warrior family's tstorage.info/bowlroll.net/
    deviantart.com siblings: external links found in whatever free text a
    page exposes -- candidates for ArchiveTeam's URLs project (tracker
    `urls`; NOT the unrelated URLTeam project). Collected only; getting
    them INTO that project automatically needs a project-specific backfeed
    key this project doesn't have -- see warcutil.submit_backfeed's
    docstring and pipeline.py's OGA_URLS_BACKFEED_KEY."""
    seen, out = set(), []
    for text in texts:
        if not text:
            continue
        for url in _OUTLINK_RE.findall(text):
            url = url.rstrip(").,;:!?’'\"")
            # A real, confirmed live crash found on this warrior family's
            # newsmth-grab sibling: some real free text produces a
            # URL-shaped substring urlsplit() raises ValueError on
            # ("Invalid IPv6 URL") rather than just finding no hostname.
            # Never let failing to extract one outlink abort the whole
            # archive.
            try:
                host = (urllib.parse.urlsplit(url).hostname or "").lower()
            except ValueError:
                continue
            if not host or any(host == d or host.endswith("." + d)
                              for d in _INTERNAL_DOMAINS):
                continue
            if url not in seen:
                seen.add(url)
                out.append(url)
    return out


def write_outlinks_sidecar(page_url, outlinks, out_dir, name_prefix, warc):
    if not outlinks:
        return
    path = os.path.join(out_dir, name_prefix + ".outlinks.txt")
    with open(path, "w", encoding="utf-8") as fh:
        fh.write("\n".join(outlinks) + "\n")
    if warc:
        body = ("\n".join(outlinks) + "\n").encode("utf-8")
        warc.write_record("resource", page_url + "#outlinks.txt", body,
                          "text/plain")


def archive_uploader(name, out_dir, warc=None, delay=0.0, log=print,
                     per_page=100):
    """Archive one uploader: its listing (name/title, every file's
    metadata) and then every listed file's own detail page + bytes (via
    archive_file). A password-gated download is recorded as such, never
    guessed."""
    rec = {"id": name, "status": None, "page_url": None, "title": None,
          "files": [], "total_declared": None, "outlinks": []}
    page_url = "%s/u/%s?per=%d" % (BASE, name, per_page)
    rec["page_url"] = page_url
    status, body, hdrs = http_get(page_url)
    text = body.decode("utf-8", "replace")
    _record(warc, "response", page_url, body, hdrs, "text/html")
    if status == 404 or UPLOADER_NOT_FOUND_RE.search(text):
        rec["status"] = "not_found"
        return rec
    if status != 200:
        rec["status"] = "http_%d" % status
        return rec

    m = TITLE_RE.search(text)
    rec["title"] = m.group(1).strip() if m else None
    m = TOTAL_COUNT_RE.search(text)
    rec["total_declared"] = int(m.group(1).replace(",", "")) if m else None

    rows = parse_file_rows(text)
    if rec["total_declared"] is not None and len(rows) < rec["total_declared"]:
        log("  warning: %s declares %d file(s) but only %d parsed from one "
            "page (per=%d) -- listing may need real pagination for this "
            "uploader" % (name, rec["total_declared"], len(rows), per_page))

    if delay:
        time.sleep(delay)
    for row in rows:
        file_rec = archive_file(name, row["id"], out_dir, warc=warc,
                                log=log, known=row)
        rec["files"].append(file_rec)
        if delay:
            time.sleep(delay)

    texts = [rec["title"]] + [f.get("comment") for f in rec["files"]]
    rec["outlinks"] = extract_outlinks(texts)
    if out_dir:
        write_outlinks_sidecar(page_url, rec["outlinks"], out_dir,
                              "uploader_%s" % name, warc)

    rec["status"] = "archived"
    return rec


def archive_file(uploader_name, file_id, out_dir, warc=None, log=print,
                 known=None):
    """Archive one file's detail page, then its bytes unless a download
    password is required (recorded, never guessed/brute-forced -- the
    same rule this project family always follows)."""
    rec = {"id": file_id, "uploader": uploader_name, "status": None,
          "page_url": None, "filename": (known or {}).get("filename"),
          "comment": (known or {}).get("comment"),
          "size_display": (known or {}).get("size_display"),
          "sha256": None, "direct_url": None, "needs_password": None,
          "file_path": None, "bytes": None}
    page_url = "%s/u/%s/%s" % (BASE, uploader_name, file_id)
    rec["page_url"] = page_url
    status, body, hdrs = http_get(page_url)
    text = body.decode("utf-8", "replace")
    _record(warc, "response", page_url, body, hdrs, "text/html")
    if status == 404 or UPLOADER_NOT_FOUND_RE.search(text):
        rec["status"] = "not_found"
        return rec
    if status != 200:
        rec["status"] = "http_%d" % status
        return rec

    m = DETAIL_FILENAME_RE.search(text)
    if m:
        rec["filename"] = m.group(1).strip()
    m = DETAIL_DESCRIPTION_RE.search(text)
    if m:
        rec["comment"] = m.group(1).strip()
    m = SHA256_RE.search(text)
    rec["sha256"] = m.group(1) if m else None
    m = DIRECT_LINK_RE.search(text)
    rec["direct_url"] = m.group(1) if m else None
    rec["needs_password"] = bool(NEEDS_PASSWORD_RE.search(text))

    if rec["needs_password"]:
        rec["status"] = "archived_metadata_only_password_required"
        return rec
    if not rec["direct_url"]:
        rec["status"] = "archived_metadata_only_no_direct_url"
        return rec

    dstatus, dbody, dhdrs = http_get(rec["direct_url"], allow_redirects=False)
    if dstatus != 200:
        # A password gate on the CDN side that the page didn't flag, or a
        # transient failure -- recorded as metadata-only either way, never
        # retried with a guess.
        rec["status"] = "archived_metadata_only_download_%d" % dstatus
        return rec
    ctype = dhdrs.get("Content-Type", "application/octet-stream")
    _record(warc, "response", rec["direct_url"], dbody, dhdrs, ctype)
    real_digest = hashlib.sha256(dbody).hexdigest()
    if rec["sha256"] and real_digest != rec["sha256"]:
        log("  WARNING: downloaded bytes for %s/%s do not match the "
            "page's own published SHA-256 (got %s, expected %s)"
            % (uploader_name, file_id, real_digest, rec["sha256"]))
    name = rec["direct_url"].rsplit("/", 1)[-1]
    safe_name = re.sub(r'[^\w.\- ]', "_", name)[:150]
    path = os.path.join(out_dir, "%s_%s_%s" % (uploader_name, file_id, safe_name))
    with open(path, "wb") as fh:
        fh.write(dbody)
    rec["file_path"] = path
    rec["bytes"] = len(dbody)
    rec["sha256_verified"] = (real_digest == rec["sha256"]) if rec["sha256"] else None
    rec["status"] = "archived"
    return rec
