# ogauploader-grab — submission brief

## 0. Why this, why now

uploader.jp (getuploader.com), a 20-year-old Japanese file host used
heavily for game mods, MMD motions, and fan translations, announced its
shutdown on 2026-10-23 (delayed from 2026-11-25 to **2026-12-23**).
ArchiveTeam already has an official effort for uploader.jp itself
(`uploaderjp-grab`/`uploaderjp-items`). This project covers somewhere
people are actively migrating *to* instead: ogauploader.com, a clone that
emerged within days of the shutdown announcement, run by a single
individual developer (confirmed via the site's own text and its
creator's own public architecture writeup) -- itself a real
single-point-of-failure risk. The ArchiveTeam wiki lists it with
"Archiving status: Unknown"; no evidence of an existing effort was found.

## 1. What this project is, in brief

Two repos, mirroring this warrior family's other `*-grab` projects:

* **`ogauploader-grab`** (this repo) -- the warrior pipeline. `ogacore.py`
  archives one uploader's full file listing plus every listed file's
  detail page and bytes (SHA-256-verified); `pipeline.py` wires that into
  a seesaw pipeline producing `.warc.zst`/`.warc.gz`.
* **`ogauploader-items`** -- the seeder. Walks the Internet Archive's own
  Wayback Machine CDX index for already-crawled `/u/<name>` captures,
  since the site itself exposes no enumerable list of uploader names.

## 2. Access model: open downloads, no "mostly metadata" problem

Unlike this warrior family's bowlroll.net/tstorage.info siblings (where
most sampled files turned out to be gated), ogauploader.com's own stated
design is "ダウンロードは登録不要" (downloading needs no registration) --
confirmed live: every file tested downloaded successfully with no
account, and the downloaded bytes matched the page's own published
SHA-256 exactly. The only real gate is a per-file password an uploader
can optionally set (confirmed live against a real example: the gated
file's direct-download URL returns HTTP 302, not the file, with no
password supplied) -- recorded as metadata-only, never guessed.

## 3. Discovery: a real, working mechanism for a site with no listing

ogauploader.com has no sequential id space, no sitemap of uploader names,
and no public directory of its own (confirmed live: `/sitemap.xml` lists
only ten static marketing pages). `ogauploader-items` queries the
Internet Archive's Wayback Machine CDX API for `ogauploader.com/u/*`
captures and extracts the distinct `<name>` segment -- confirmed live to
return 15 distinct real uploader names as of 2026-12-02, several
referencing the Japanese adult game COM3D2's modding community
(`com3d2_01`, `kuki_soji_com3d2_mod`, `umicom3d2_1`), the same general
niche this warrior family's bowlroll.net/tstorage.info siblings cover.

This is explicitly a lower bound, stated as such in the tool's own
`--survey` output: the site is roughly six weeks old at the time of
writing and growing as the uploader.jp deadline approaches, so most
uploaders that will ever exist here don't exist yet, and most that do
exist today likely haven't been crawled by anything that feeds Wayback
yet. `--extra-names` accepts a manually-collected supplementary list for
names found by other means (e.g. directly searching X/Twitter), which
this tool does not do itself (no API key for that).

## 4. Test status

```
$ python3 tests/test_core.py      # 10 test functions, all pass
$ python3 tests/test_pipeline.py  # 8 test functions, all pass
```

(`ogauploader-items` has its own `tests/test_items.py`, 5 test functions,
all pass.) All three suites are fully offline (mocked HTML/CDX responses,
stubbed seesaw) and pass on a fresh clone.

**Live-verified, not just unit-tested**: `ogacore.archive_uploader()` and
`archive_file()` were run directly against the real site during
development -- a real uploader (`mattarityper`, 8 files) archived
completely with every SHA-256 verified; a real password-gated uploader
(`elenova9`) correctly recorded both its files as metadata-only with zero
download attempts; a nonexistent uploader name correctly returned
`not_found`; a second real file by the same uploader, fetched
immediately after the first, confirmed the WARC carries proper
response/request record pairs for every real HTTP transaction and none
at all for the gated file's (never-attempted) download.

**The actual, unmodified ArchiveTeam Warrior appliance (`run-warrior3`)
was run against this project, live, end to end** -- the same standard
this warrior family's bowlroll.net/tstorage.info/gaia-grab/tieba-grab
siblings' SUBMISSION.md documents, reusing the exact same mock-tracker/
real-rsync-daemon harness. Only those AT-infrastructure endpoints were
mocked; the live ogauploader.com site was left completely untouched.
Result: registered, archived a real uploader (`mattarityper`, all 8 real
files listed and downloaded, every SHA-256 verified), uploaded a valid
WARC via the real rsync daemon under the correct naming convention, got
a tracker `done` confirmation. The WARC passes `warcio check`. (This
round also caught and fixed a real, separate bug: the WARC's own
`software` field had been copied from a template and still said
`tstorage-grab`.)

**Outlink extraction/backfeed added after this round of validation**,
matching every one of this warrior family's older siblings: an
uploader's title and every file's comment are now scanned for external
links (`ogacore.extract_outlinks()`), written to a WARC `resource`
record/sidecar file, and optionally fed live into ArchiveTeam's URLs
project via `warcutil.submit_backfeed()` when an operator sets
`OGA_URLS_BACKFEED_KEY` (off by default, same convention as README.md
documents; this pipeline already defined the key constant but never
used it before this addition). `ogaup.net`, this service's own CDN host,
is excluded from outlinks alongside `ogauploader.com` itself. This
project's own implementation already includes a fix for a real bug a
sibling project (`newsmth-grab`) surfaced while adding the identical
feature: `urlsplit()` can raise `ValueError` ("Invalid IPv6 URL") on some
real URL-shaped text instead of just finding no hostname, which would
otherwise crash the whole archive call -- guarded against here from the
start, with a regression test.

## 5. Still open

* **No real tracker, channel, or project id.** `ogauploader-items`'
  output is a seed file an ArchiveTeam admin would need to load into a
  real tracker queue.
* **Discovery is a lower bound, not a census** (see §3) -- expected to
  improve as the site grows and gets crawled more, and as an operator
  supplies `--extra-names`.
* **Uploader-level view passwords** (mentioned in the site's own feature
  list, gating an entire uploader's listing, not just one file) were not
  encountered in any of the real uploaders tested this round -- the code
  path for a fully-gated listing (HTTP 200 with no file rows and no
  `total_declared` match) falls back to the generic "fewer rows than
  declared" warning rather than a dedicated status, since no real example
  was available to confirm the actual page shape against.
