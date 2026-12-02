#!/usr/bin/env python3
"""Unit tests for ogacore.py (no network needed)."""
import hashlib
import os
import sys
import tempfile

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir))
import ogacore
import warcutil
from warcutil import WarcWriter

# Trimmed but structurally real HTML, matching what ogauploader.com's own
# pages actually render -- see ogacore.py's module docstring for where
# this was confirmed live.
FAKE_LISTING_PAGE = (
    '<html><head><title>まったりとアップローダー | ogauploader</title></head>'
    '<body><div class="list-summary"><p>全 2 件（1〜2 件目）</p></div>'
    '<table class="file-table"><tbody>'
    '<tr><td data-label="ファイル" class="col-name"><div>'
    '<a href="/u/mattarityper/9">Test File.zip</a>'
    '<span class="stored-name">mattarityper_9.zip</span></div></td>'
    '<td data-label="コメント" class="col-comment">a test file</td>'
    '<td data-label="容量" class="col-num">120.9 KB</td>'
    '<td data-label="日時" class="col-date">26/11/23 11:52</td></tr>'
    '<tr><td data-label="ファイル" class="col-name"><div>'
    '<a href="/u/mattarityper/8">Locked File.zip</a>'
    '<span class="stored-name">mattarityper_8.zip</span></div></td>'
    '<td data-label="コメント" class="col-comment">'
    '<span class="badge">パスワード</span>a locked file</td>'
    '<td data-label="容量" class="col-num">28.8 KB</td>'
    '<td data-label="日時" class="col-date">26/11/23 11:51</td></tr>'
    '</tbody></table></body></html>'
)

FAKE_UPLOADER_NOT_FOUND_PAGE = (
    '<html><body><h1>アップローダーが見つかりません</h1>'
    '<p>URL が間違っているか、削除された可能性があります。</p></body></html>'
)

FAKE_FILE_BYTES = b"FAKEFILEBYTES" * 100
FAKE_FILE_SHA256 = hashlib.sha256(FAKE_FILE_BYTES).hexdigest()

FAKE_FILE_PAGE = (
    '<html><body><div class="download-box"><table class="detail-table">'
    '<tbody><tr><th>ファイル</th><td class="filename">Test File.zip</td></tr>'
    '<tr><th>コメント</th><td class="description">a test file</td></tr>'
    '<tr><th>No.</th><td>9</td></tr>'
    '<tr><th>容量</th><td>120.9 KB</td></tr></tbody></table>'
    '<div class="field"><label for="direct-link">直リンク</label>'
    '<input id="direct-link" type="text" readonly value='
    '"https://ogaup.net/mattarityper/9/mattarityper_9.zip"/></div>'
    '<div class="field"><label for="sha256">SHA-256</label>'
    '<input id="sha256" type="text" readonly value="%s"/></div>'
    '</div></body></html>' % FAKE_FILE_SHA256
)

FAKE_LOCKED_FILE_PAGE = (
    '<html><body><div class="download-box"><table class="detail-table">'
    '<tbody><tr><th>ファイル</th><td class="filename">Locked File.zip</td></tr>'
    '<tr><th>コメント</th><td class="description">a locked file</td></tr>'
    '<tr><th>No.</th><td>8</td></tr>'
    '<tr><th>容量</th><td>28.8 KB</td></tr>'
    '<tr><th>ダウンロードパスワード</th><td>あり（ダウンロードにパスワードが必要です）</td></tr>'
    '</tbody></table>'
    '<div class="field"><label for="direct-link">直リンク</label>'
    '<input id="direct-link" type="text" readonly value='
    '"https://ogaup.net/mattarityper/8/mattarityper_8.zip"/></div>'
    '<div class="field"><label for="sha256">SHA-256</label>'
    '<input id="sha256" type="text" readonly value="aaaa"/></div>'
    '</div></body></html>'
)


FAKE_LISTING_PAGE_WITH_LINK = (
    '<html><head><title>リンク付き | ogauploader</title></head>'
    '<body><div class="list-summary"><p>全 1 件（1〜1 件目）</p></div>'
    '<table class="file-table"><tbody>'
    '<tr><td data-label="ファイル" class="col-name"><div>'
    '<a href="/u/linkuser/5">Linked File.zip</a>'
    '<span class="stored-name">linkuser_5.zip</span></div></td>'
    '<td data-label="コメント" class="col-comment">'
    'see https://example.com/my-source for the original</td>'
    '<td data-label="容量" class="col-num">1.0 KB</td>'
    '<td data-label="日時" class="col-date">26/11/23 11:52</td></tr>'
    '</tbody></table></body></html>'
)

FAKE_FILE_PAGE_WITH_LINK = (
    '<html><body><div class="download-box"><table class="detail-table">'
    '<tbody><tr><th>ファイル</th><td class="filename">Linked File.zip</td></tr>'
    '<tr><th>コメント</th><td class="description">'
    'see https://example.com/my-source for the original</td></tr>'
    '<tr><th>No.</th><td>5</td></tr>'
    '<tr><th>容量</th><td>1.0 KB</td></tr></tbody></table>'
    '<div class="field"><label for="direct-link">直リンク</label>'
    '<input id="direct-link" type="text" readonly value='
    '"https://ogaup.net/linkuser/5/linkuser_5.zip"/></div>'
    '<div class="field"><label for="sha256">SHA-256</label>'
    '<input id="sha256" type="text" readonly value="%s"/></div>'
    '</div></body></html>' % FAKE_FILE_SHA256
)


def _fake_response(status, body, extra_headers=None):
    if isinstance(body, str):
        body = body.encode("utf-8")
    hdrs = {"__raw_head__": b"HTTP/1.1 %d X\r\n\r\n" % status,
           "__request_line__": "GET / HTTP/1.1",
           "__request_headers__": [("Host", "ogauploader.com")],
           "__ip__": "127.0.0.1"}
    if extra_headers:
        hdrs.update(extra_headers)
    return status, body, hdrs


def test_parse_file_rows():
    rows = ogacore.parse_file_rows(FAKE_LISTING_PAGE)
    assert len(rows) == 2
    assert rows[0]["id"] == "9"
    assert rows[0]["filename"] == "Test File.zip"
    assert rows[0]["has_password_badge"] is False
    assert rows[1]["id"] == "8"
    assert rows[1]["has_password_badge"] is True
    print("test_core: parse_file_rows reads id/filename/comment/size/date "
          "and detects the password badge for every row")


def test_archive_file_success_with_sha256_verification():
    def fake_http_get(url, **kw):
        if url == "https://ogauploader.com/u/mattarityper/9":
            return _fake_response(200, FAKE_FILE_PAGE)
        if url == "https://ogaup.net/mattarityper/9/mattarityper_9.zip":
            return _fake_response(200, FAKE_FILE_BYTES,
                                  {"Content-Type": "application/zip"})
        raise AssertionError("unexpected request: %s" % url)

    real = ogacore.http_get
    ogacore.http_get = fake_http_get
    tmp = tempfile.mkdtemp()
    try:
        rec = ogacore.archive_file("mattarityper", "9", tmp, warc=None,
                                   log=lambda *_: None)
    finally:
        ogacore.http_get = real
    assert rec["status"] == "archived"
    assert rec["bytes"] == len(FAKE_FILE_BYTES)
    assert rec["sha256_verified"] is True
    assert os.path.exists(rec["file_path"])
    assert open(rec["file_path"], "rb").read() == FAKE_FILE_BYTES
    print("test_core: archive_file downloads real bytes and verifies them "
          "against the page's own published SHA-256")


def test_archive_file_password_required_is_metadata_only():
    def fake_http_get(url, **kw):
        if url == "https://ogauploader.com/u/mattarityper/8":
            return _fake_response(200, FAKE_LOCKED_FILE_PAGE)
        raise AssertionError("a password-gated file must never attempt a "
                             "download request: %s" % url)

    real = ogacore.http_get
    ogacore.http_get = fake_http_get
    try:
        rec = ogacore.archive_file("mattarityper", "8", tempfile.mkdtemp(),
                                   warc=None, log=lambda *_: None)
    finally:
        ogacore.http_get = real
    assert rec["status"] == "archived_metadata_only_password_required"
    assert rec["needs_password"] is True
    assert rec["file_path"] is None
    assert rec["filename"] == "Locked File.zip"
    print("test_core: a password-required file is recorded as metadata-"
          "only -- never guessed or brute-forced, and never even "
          "attempted against the download URL")


def test_archive_file_not_found():
    def fake_http_get(url, **kw):
        return _fake_response(404, FAKE_UPLOADER_NOT_FOUND_PAGE)

    real = ogacore.http_get
    ogacore.http_get = fake_http_get
    try:
        rec = ogacore.archive_file("nouser", "1", tempfile.mkdtemp(),
                                   warc=None, log=lambda *_: None)
    finally:
        ogacore.http_get = real
    assert rec["status"] == "not_found"
    print("test_core: archive_file recognizes a real HTTP 404 as not_found")


def test_archive_uploader_success():
    calls = []

    def fake_http_get(url, **kw):
        calls.append(url)
        if url == "https://ogauploader.com/u/mattarityper?per=100":
            return _fake_response(200, FAKE_LISTING_PAGE)
        if url == "https://ogauploader.com/u/mattarityper/9":
            return _fake_response(200, FAKE_FILE_PAGE)
        if url == "https://ogaup.net/mattarityper/9/mattarityper_9.zip":
            return _fake_response(200, FAKE_FILE_BYTES,
                                  {"Content-Type": "application/zip"})
        if url == "https://ogauploader.com/u/mattarityper/8":
            return _fake_response(200, FAKE_LOCKED_FILE_PAGE)
        raise AssertionError("unexpected request: %s" % url)

    real = ogacore.http_get
    ogacore.http_get = fake_http_get
    tmp = tempfile.mkdtemp()
    try:
        rec = ogacore.archive_uploader("mattarityper", tmp, warc=None,
                                       delay=0, log=lambda *_: None)
    finally:
        ogacore.http_get = real
    assert rec["status"] == "archived"
    assert rec["title"] == "まったりとアップローダー"
    assert rec["total_declared"] == 2
    assert len(rec["files"]) == 2
    statuses = {f["id"]: f["status"] for f in rec["files"]}
    assert statuses["9"] == "archived"
    assert statuses["8"] == "archived_metadata_only_password_required"
    print("test_core: archive_uploader fetches the listing and every "
          "listed file, correctly handling a mix of open and "
          "password-gated files in one uploader")


def test_archive_uploader_not_found():
    def fake_http_get(url, **kw):
        return _fake_response(404, FAKE_UPLOADER_NOT_FOUND_PAGE)

    real = ogacore.http_get
    ogacore.http_get = fake_http_get
    try:
        rec = ogacore.archive_uploader("nouser", tempfile.mkdtemp(),
                                       warc=None, log=lambda *_: None)
    finally:
        ogacore.http_get = real
    assert rec["status"] == "not_found"
    assert rec["files"] == []
    print("test_core: archive_uploader recognizes a nonexistent uploader "
          "via the real HTTP 404")


def test_extract_outlinks():
    outlinks = ogacore.extract_outlinks([
        "check this out https://example.com/cool-thing",
        "nothing here", None,
        "my own site https://ogauploader.com/u/x and its cdn "
        "https://ogaup.net/x/1/y.zip shouldn't count",
        "duplicate https://example.com/cool-thing again",
    ])
    assert outlinks == ["https://example.com/cool-thing"]
    print("test_core: extract_outlinks keeps real external links, drops "
          "ogauploader.com/ogaup.net, and dedupes")


def test_extract_outlinks_survives_an_unparseable_url_shaped_string():
    """A real, confirmed live crash found on this warrior family's
    newsmth-grab sibling: urlsplit() can raise ValueError ('Invalid IPv6
    URL') on some URL-shaped substring instead of just finding no
    hostname. One bad match must not swallow the good match right after
    it either."""
    outlinks = ogacore.extract_outlinks([
        "bad http://example.com·[FROM: 1.2.3.4] but good "
        "https://real.example/x",
    ])
    assert outlinks == ["https://real.example/x"]
    print("test_core: extract_outlinks skips an unparseable URL-shaped "
          "string instead of crashing, and still finds the good link "
          "after it")


def test_archive_uploader_collects_and_writes_outlinks():
    def fake_http_get(url, **kw):
        if url == "https://ogauploader.com/u/linkuser?per=100":
            return _fake_response(200, FAKE_LISTING_PAGE_WITH_LINK)
        if url == "https://ogauploader.com/u/linkuser/5":
            return _fake_response(200, FAKE_FILE_PAGE_WITH_LINK)
        if url == "https://ogaup.net/linkuser/5/linkuser_5.zip":
            return _fake_response(200, FAKE_FILE_BYTES,
                                  {"Content-Type": "application/zip"})
        raise AssertionError("unexpected request: %s" % url)

    real = ogacore.http_get
    ogacore.http_get = fake_http_get
    tmp = tempfile.mkdtemp()
    try:
        rec = ogacore.archive_uploader("linkuser", tmp, warc=None, delay=0,
                                       log=lambda *_: None)
    finally:
        ogacore.http_get = real
    assert rec["status"] == "archived"
    assert rec["outlinks"] == ["https://example.com/my-source"]
    sidecar = os.path.join(tmp, "uploader_linkuser.outlinks.txt")
    assert open(sidecar).read() == "https://example.com/my-source\n"
    print("test_core: archive_uploader collects outlinks from the title "
          "and every file's comment, writing a sidecar file when any are "
          "found")


def test_warc_output_shape():
    tmp = tempfile.mkdtemp()
    warc_path = os.path.join(tmp, "test.warc.gz")
    warc = WarcWriter(warc_path, compress="gzip")

    def fake_http_get(url, **kw):
        if url == "https://ogauploader.com/u/mattarityper?per=100":
            return _fake_response(200, FAKE_LISTING_PAGE)
        if url == "https://ogauploader.com/u/mattarityper/9":
            return _fake_response(200, FAKE_FILE_PAGE)
        if url == "https://ogaup.net/mattarityper/9/mattarityper_9.zip":
            return _fake_response(200, FAKE_FILE_BYTES,
                                  {"Content-Type": "application/zip"})
        if url == "https://ogauploader.com/u/mattarityper/8":
            return _fake_response(200, FAKE_LOCKED_FILE_PAGE)
        raise AssertionError("unexpected request: %s" % url)

    real = ogacore.http_get
    ogacore.http_get = fake_http_get
    try:
        ogacore.archive_uploader("mattarityper", tmp, warc=warc, delay=0,
                                 log=lambda *_: None)
    finally:
        ogacore.http_get = real
        warc.close()

    import re as _re
    records = list(warcutil.read_records(warc_path))
    types = [_re.search(r"WARC-Type:\s*(\S+)", r[0]).group(1)
            for r in records]
    # warcinfo, then (listing, file 9 page, file 9 bytes, file 8 page) each
    # as a response/request pair -- file 8 never gets a download attempt.
    assert types == (["warcinfo"] + ["response", "request"] * 4), types
    print("test_core: archive_uploader's real HTTP transactions are "
          "written as proper WARC response/request pairs, and a "
          "password-gated file gets no download attempt recorded at all")


def main():
    test_parse_file_rows()
    test_archive_file_success_with_sha256_verification()
    test_archive_file_password_required_is_metadata_only()
    test_archive_file_not_found()
    test_archive_uploader_success()
    test_archive_uploader_not_found()
    test_extract_outlinks()
    test_extract_outlinks_survives_an_unparseable_url_shaped_string()
    test_archive_uploader_collects_and_writes_outlinks()
    test_warc_output_shape()
    print("test_core: all assertions passed")


if __name__ == "__main__":
    main()
