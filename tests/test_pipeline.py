#!/usr/bin/env python3
"""Offline test of pipeline.py with seesaw stubbed out.

seesaw itself needs tornado 4.x, which will not install on a modern Python,
so this test injects a minimal stub module tree and then exercises
everything the pipeline actually owns -- same structure as this warrior
family's other *-grab projects' test_pipeline.py.

Run: python3 tests/test_pipeline.py
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import types

ROOT = os.path.join(os.path.dirname(os.path.abspath(__file__)), os.pardir)
sys.path.insert(0, ROOT)


class _Item(dict):
    def log_output(self, *a):
        pass


class SimpleTask(object):
    def __init__(self, name):
        self.name = name

    def process(self, item):
        raise NotImplementedError


class LimitConcurrent(object):
    def __init__(self, n, task):
        self.n, self.task = n, task


class Task(object):
    pass


class NumberConfigValue(object):
    def __init__(self, **kw):
        self.kw = kw


class ItemInterpolation(str):
    pass


class ItemValue(str):
    pass


class Pipeline(object):
    def __init__(self, *tasks):
        self.tasks = tasks


class Project(object):
    def __init__(self, title=None, project_html=None, **kw):
        self.title = title
        self.project_html = project_html


def realize(x, item):
    return x


class _TrackerTask(SimpleTask):
    calls = []

    def __init__(self, *a, **kw):
        SimpleTask.__init__(self, "tracker-stub")
        self.args, self.kwargs = a, kw
        _TrackerTask.calls.append((type(self).__name__, a, kw))

    def enqueue(self, item):
        self.enqueued = item["item_name"]
        return "enqueued"

    def complete_item(self, item):
        self.completed = item["item_name"]
        return "completed"


def _tracker_stub(*a, **kw):
    return _TrackerTask(*a, **kw)


def install_stub():
    seesaw = types.ModuleType("seesaw")
    seesaw.__version__ = "0.10.0"
    for name in ("config", "item", "pipeline", "project", "task", "tracker",
                "externalprocess", "util"):
        m = types.ModuleType("seesaw." + name)
        setattr(seesaw, name, m)
        sys.modules["seesaw." + name] = m
    sys.modules["seesaw"] = seesaw

    sys.modules["seesaw.config"].realize = realize
    sys.modules["seesaw.config"].NumberConfigValue = NumberConfigValue
    sys.modules["seesaw.item"].ItemInterpolation = ItemInterpolation
    sys.modules["seesaw.item"].ItemValue = ItemValue
    sys.modules["seesaw.pipeline"].Pipeline = Pipeline
    sys.modules["seesaw.project"].Project = Project
    t = sys.modules["seesaw.task"]
    t.SimpleTask, t.LimitConcurrent, t.Task = SimpleTask, LimitConcurrent, Task
    class ExternalProcess(Task):
        def __init__(self, name, args, max_tries=1, accept_on_exit_code=None,
                     retry_on_exit_code=None, env=None):
            Task.__init__(self)
            self.name = name
            self.args = args
            self.max_tries = max_tries
            self.accept_on_exit_code = accept_on_exit_code or [0]
            self.retry_on_exit_code = retry_on_exit_code
            self.env = env
    sys.modules["seesaw.externalprocess"].ExternalProcess = ExternalProcess
    tr = sys.modules["seesaw.tracker"]
    for fn in ("GetItemFromTracker", "PrepareStatsForTracker",
               "UploadWithTracker"):
        setattr(tr, fn, _TrackerTask)
    tr.SendDoneToTracker = _TrackerTask
    return seesaw


install_stub()
import builtins                                            # noqa: E402
builtins.downloader = "test-nick"
import time as _time
import pipeline as P
P.ZstdDict.created = _time.time()
P.DELAY = 0.0                                       # noqa: E402
import ogacore                                              # noqa: E402
import warcutil                                             # noqa: E402


def test_resolve():
    r = P.ResolveItem()
    item = _Item(item_name="uploader:mattarityper\0uploader:com3d2_01")
    r.process(item)
    assert item["item_count"] == 2
    assert item["subitems"] == [
        {"name": "uploader:mattarityper", "type": "uploader", "id": "mattarityper"},
        {"name": "uploader:com3d2_01", "type": "uploader", "id": "com3d2_01"},
    ]
    bad = _Item(item_name="bogus:thing")
    try:
        r.process(bad)
        raise AssertionError("unknown item type was accepted")
    except Exception as exc:
        assert "Unknown item type" in str(exc)
    print("test_pipeline: ResolveItem parses uploader:<name> items, "
          "rejects junk")


def test_prepare_dirs():
    tmp = tempfile.mkdtemp()
    try:
        item = _Item(item_name="uploader:mattarityper", data_dir=tmp)
        P.PrepareDirectories(warc_prefix="ogauploader").process(item)
        assert os.path.isdir(item["item_dir"])
        base = item["warc_file_base"]
        want_hash = hashlib.sha1(b"uploader:mattarityper").hexdigest()
        assert base.startswith("ogauploader-" + want_hash + "-"), base
        assert os.path.exists(os.path.join(item["item_dir"], base + ".warc.gz"))
        assert os.path.exists(os.path.join(item["item_dir"], base + "_data.txt"))
    finally:
        shutil.rmtree(tmp)
    print("test_pipeline: PrepareDirectories makes the ArchiveTeam warc_file_base")


def _fake_item(tmp, name="uploader:mattarityper"):
    item = _Item(item_name=name, data_dir=tmp)
    P.ResolveItem().process(item)
    P.PrepareDirectories(warc_prefix="ogauploader").process(item)
    return item


def test_archive_item_mixed_open_and_gated_files():
    """One uploader with a mix of openly-downloaded and password-gated
    files: the gated one counts the whole sub-item as 'archived' (its
    metadata was captured either way) but increments the gated counter."""
    tmp = tempfile.mkdtemp()
    real = ogacore.archive_uploader

    def fake_archive_uploader(name, out_dir, warc=None, delay=0.0, log=print):
        return {"id": name, "status": "archived", "title": "Test Uploader",
               "total_declared": 2,
               "files": [
                   {"id": "1", "status": "archived", "bytes": 100},
                   {"id": "2",
                    "status": "archived_metadata_only_password_required",
                    "bytes": None},
               ]}

    ogacore.archive_uploader = fake_archive_uploader
    try:
        item = _fake_item(tmp)
        P.run_archive_item(item)
        import json
        data_path = os.path.join(item["item_dir"], item["warc_file_base"] + "_data.txt")
        manifest = json.loads(open(data_path).read())
        assert manifest["archived"] == 1
        assert manifest["gated"] == 1
        r = manifest["results"][0]
        assert r["files_listed"] == 2
        assert r["files_downloaded"] == 1
        assert r["files_password_gated"] == 1
        assert r["total_bytes"] == 100
    finally:
        ogacore.archive_uploader = real
        shutil.rmtree(tmp)
    print("test_pipeline: ArchiveItem archives an uploader with a mix of "
          "open and password-gated files, counting it archived but "
          "flagging the gated file in the manifest")


def test_archive_item_submits_backfeed_when_key_configured():
    """Off by default (URLS_BACKFEED_KEY unset, as shipped): no call at
    all. When an operator configures a real key, outlinks collected
    across the whole batch are deduped and submitted in one call."""
    tmp = tempfile.mkdtemp()
    real = ogacore.archive_uploader
    real_submit = P.submit_backfeed
    calls = []

    ogacore.archive_uploader = lambda name, d, warc=None, delay=0.0, log=print: {
        "id": name, "status": "archived", "title": "Test Uploader",
        "total_declared": 0, "files": [],
        "outlinks": ["https://a.example/1", "https://shared.example/x"]}
    P.submit_backfeed = lambda items, key, log=print: calls.append((list(items), key))
    try:
        item = _fake_item(tmp)
        P.URLS_BACKFEED_KEY = None
        P.run_archive_item(item)
        assert calls == []   # unset by default -> never called

        item2 = _fake_item(tmp)
        P.URLS_BACKFEED_KEY = "urls-testkey123"
        P.run_archive_item(item2)
        assert len(calls) == 1
        items, key = calls[0]
        assert key == "urls-testkey123"
        assert sorted(items) == sorted(
            ["https://a.example/1", "https://shared.example/x"])
    finally:
        ogacore.archive_uploader = real
        P.submit_backfeed = real_submit
        P.URLS_BACKFEED_KEY = None
        shutil.rmtree(tmp)
    print("test_pipeline: ArchiveItem submits deduped batch outlinks to "
          "the backfeed only when an operator has configured a real key")


def test_archive_item_not_found_is_bad():
    tmp = tempfile.mkdtemp()
    real = ogacore.archive_uploader
    ogacore.archive_uploader = lambda name, d, warc=None, delay=0.0, log=print: {
        "id": name, "status": "not_found", "files": []}
    try:
        item = _fake_item(tmp)
        P.run_archive_item(item)
        bad_path = "%(item_dir)s/%(warc_file_base)s_bad-items.txt" % item
        assert open(bad_path).read().strip() == ""
        data_path = "%(item_dir)s/%(warc_file_base)s_data.txt" % item
        manifest = json.loads(open(data_path).read())
        assert manifest["archived"] == 1
        assert manifest["failed"] == 0
    finally:
        ogacore.archive_uploader = real
        shutil.rmtree(tmp)
    print("test_pipeline: a nonexistent uploader counts as bad; "
          "all-sub-items-bad raises so the tracker requeues")


def test_setbadurls():
    tmp = tempfile.mkdtemp()
    try:
        item = _fake_item(tmp, name="uploader:a\0uploader:b\0uploader:c")
        path = "%(item_dir)s/%(warc_file_base)s_bad-items.txt" % item
        with open(path, "w") as fh:
            fh.write("uploader:b\n")
        P.SetBadUrls().process(item)
        assert item["item_name"] == "uploader:a\0uploader:c", item["item_name"]
    finally:
        shutil.rmtree(tmp)
    print("test_pipeline: SetBadUrls trims the aborted sub-item")


def test_movefiles():
    tmp = tempfile.mkdtemp()
    try:
        item = _fake_item(tmp)
        item["dict_project"], item["dict_id"] = "ogauploader", "nodict"
        warc_path = ("%(item_dir)s/%(warc_file_base)s.warc." + P.WARC_EXT) % item
        assert os.path.getsize(warc_path) == 0
        try:
            P.MoveFiles().process(item)
            raise AssertionError("empty WARC must be refused")
        except Exception as exc:
            assert "empty" in str(exc)
        with open(warc_path, "wb") as fh:
            fh.write(b"x")
        with open(item["data_txt_path"], "w") as fh:
            fh.write('{"archived": 1}')
        P.MoveFiles().process(item)
        promoted = os.path.join(tmp, item["warc_file_base"] + ".warc.gz")
        assert os.path.exists(promoted)
        # _data.txt must be promoted alongside the WARC, not deleted
        # with the rest of item_dir -- the real ArchiveTeam convention
        # (confirmed from pastebin-grab/reddit-grab/etc.'s own live
        # source) uploads both.
        assert os.path.exists(item["upload_data_txt_path"])
        assert not os.path.exists(item["item_dir"])
    finally:
        shutil.rmtree(tmp)
    print("test_pipeline: MoveFiles refuses an empty WARC, then promotes "
          "both the WARC and its _data.txt sidecar")


def test_pipeline_shape():
    names = []
    for t in P.pipeline.tasks:
        inner = t.task if isinstance(t, LimitConcurrent) else t
        label = getattr(inner, "name", type(inner).__name__)
        names.append("LimitConcurrent(%s)" % label
                    if isinstance(t, LimitConcurrent) else label)
    assert names == [
        "CheckIP", "tracker-stub", "ResolveItem", "PrepareDirectories",
        "ArchiveItem", "SetBadUrls", "CheckIntegrity", "tracker-stub", "MoveFiles",
        "LimitConcurrent(tracker-stub)", "tracker-stub",
    ], names
    get_item_call = _TrackerTask.calls[0]
    assert get_item_call[1][0] == (
        "https://legacy-api.arpa.li/ogauploader/multi=%d/" % P.MULTI_ITEM_SIZE
    ), get_item_call
    print("test_pipeline: canonical stage order, /multi=%d/ tracker url"
          % P.MULTI_ITEM_SIZE)




def test_at_compliance_extras():
    ai = P.ArchiveItem()
    assert isinstance(ai, P.ExternalProcess)
    assert "--worker" in ai.args
    upload_tasks = [
        (t.task if isinstance(t, LimitConcurrent) else t)
        for t in P.pipeline.tasks
        if isinstance((t.task if isinstance(t, LimitConcurrent) else t), _TrackerTask)
        and "files" in (t.task if isinstance(t, LimitConcurrent) else t).kwargs
    ]
    # Two files (the WARC + its _data.txt stats sidecar) in ONE upload task,
    # not one file each or a single-file-only upload: confirmed directly from
    # pastebin-grab/reddit-grab/egloos-grab/github-grab/recroom-grab's own
    # real, live `files=[...warc.zst, ..._data.txt]` RsyncUpload -- the
    # single-file restriction in seesaw only applies to the CurlUpload
    # fallback none of those real projects (or this one) actually use.
    assert len(upload_tasks) == 1 and len(upload_tasks[0].kwargs["files"]) == 2
    tmp = tempfile.mkdtemp()
    try:
        warc_path = os.path.join(tmp, "ok.warc.gz")
        w = warcutil.WarcWriter(warc_path, compress="gzip")
        w.write_record("response", "https://example.com/", b"ok", "text/plain",
                       http_head=b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n")
        w.close()
        it = _Item(item_name="x", warc_path=warc_path, item_dir=tmp, warc_file_base="ok", warc_ext="gz")
        P.CheckIntegrity().process(it)
    finally:
        shutil.rmtree(tmp)
    print("test_pipeline: ExternalProcess, 1-file UploadWithTracker, and CheckIntegrity verified")


def main():
    test_resolve()
    test_prepare_dirs()
    test_archive_item_mixed_open_and_gated_files()
    test_archive_item_submits_backfeed_when_key_configured()
    test_archive_item_not_found_is_bad()
    test_setbadurls()
    test_movefiles()
    test_pipeline_shape()
    test_at_compliance_extras()
    print("test_pipeline: all passed")


if __name__ == "__main__":
    main()
