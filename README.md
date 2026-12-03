# ogauploader-grab

An ArchiveTeam-style warrior pipeline for [ogauploader.com](https://ogauploader.com/),
a brand-new (launched late October 2026) Japanese rental-locker file host.
Companion seeder: `ogauploader-items`. This is a new, independent project
proposal -- it has not gone through ArchiveTeam's review process.

## Why this, why now

ogauploader.com exists specifically because [uploader.jp](https://uploader.jp/)
(also known as getuploader.com), a 20-year-old Japanese file-hosting service
widely used for game mods, MMD motions, and fan translations, announced its
own shutdown on 2026-10-23 (originally scheduled for 2026-11-25, delayed to
**2026-12-23**). ogauploader.com is one of the clone services that emerged
as a migration target. It is run by a single individual developer (confirmed
via the site's own text, "ogauploader は個人で運営しているサービスです", and
its creator's own public architecture writeup) -- so it is itself a real
single-point-of-failure risk, not just a passive archive target. A site
built as a safety net for a dying file host, run by one person, with no
track record, is exactly the kind of thing this warrior family exists to
hedge against.

ArchiveTeam already runs an official, separate effort for uploader.jp
itself (`uploaderjp-grab`/`uploaderjp-items`, tracker channel
`#deloaderjp`); this project does not duplicate that. It covers the new
site people are actively migrating *to*, which has no coverage of its own
yet (confirmed: listed on the ArchiveTeam wiki with "Archiving status:
Unknown").

## Scope

Every uploader's full file listing (name, comment, size, upload date,
download count) and every listed file's own detail page (the above plus
its SHA-256 and direct download URL) and bytes, fetched via the site's
open, no-account-needed download flow and verified against the page's own
published SHA-256. A per-file download password, when the uploader set
one, is recorded (metadata only) -- never guessed or brute-forced, the
same rule every project in this family follows for any access control.

External links found in an uploader's title or a file's comment are also
collected (`outlinks` -- candidates for ArchiveTeam's **URLs** project,
tracker `urls`, IA collection `archiveteam_urls` -- not the older,
unrelated URLTeam project -- see `ogacore.extract_outlinks()`).
ArchiveTeam's real, official `*-grab` projects feed these into the URLs
project automatically, at archive time, via a live backfeed API
(`POST https://v1.api.tracker.archiveteam.org/backfeed/legacy/<key>`, confirmed
directly from `deviantart-grab`/`reddit-grab`/`subscene-grab`/
`bufftoon-grab`/`youtube-grab`'s own source) -- this pipeline implements
the identical mechanism (`warcutil.submit_backfeed()`, wired in via
`OGA_URLS_BACKFEED_KEY`), but ships it **off by default**, because
`<key>` is a project-and-queue-specific credential only ArchiveTeam
issues once a project is actually registered, and this one isn't. Without
a key, outlinks fall back to the sidecar/WARC `resource` record they've
always gotten.

## How it works

Traced live, not guessed:

```
GET  /u/<name>                 an uploader's file listing (20/page by
                                default; ?per=100 fits a large uploader
                                in one fetch)
GET  /u/<name>/<id>            one file's detail page: filename, comment,
                                size, SHA-256, direct download URL, and
                                whether a password is required
GET  https://ogaup.net/<name>/<id>/<stored-name>
                                the file's actual bytes, on a separate
                                domain from the UI/API (confirmed via the
                                site creator's own architecture writeup:
                                one Cloudflare Worker handles both
                                domains, download delivery is split to
                                ogaup.net) -- open to anyone with no
                                account, UNLESS the uploader set a
                                download password, in which case this
                                same URL returns a redirect instead of
                                the file (confirmed live).
```

A nonexistent uploader name or file id returns a clean HTTP 404 with the
real title "アップローダーが見つかりません" -- no "always 200" anti-pattern
to work around.

**What is NOT archived:** a password-protected file's bytes (metadata
still captured); anything not reachable because its uploader name was
never seeded (see "Discovery" below).

### Discovery

ogauploader.com has no sequential id space, no sitemap of uploader names,
and no public directory or "latest uploaders" listing on the site itself
(confirmed live: `/sitemap.xml` lists only ten static marketing pages). An
uploader name is a free-text slug its creator picks at signup, and the
only way to learn one is wherever it gets shared externally. `ogauploader-items`
uses the Internet Archive's own Wayback Machine CDX index to find real,
already-crawled `/u/<name>` captures -- a real, working mechanism today
(confirmed live: 15 distinct names recovered this way as of 2026-12-02),
though necessarily a small fraction of what exists, since the site is only
about six weeks old and growing. See that repo's README for the full
methodology and an honest statement of how early-stage this corpus is.

### Before you run this: concurrency and IP visibility

ogauploader.com is a single-operator service with no stated capacity
planning for bulk archiving traffic. **Recommended concurrency: 1**,
conservative specifically because overloading the one service meant to
help a dying site's users would be a strange way to help them. Running
this exposes your IP to ogauploader.com/ogaup.net and to whatever
tracker/rsync target you configure, same as any crawler.

## Setup instructions

### Docker (recommended)

```
docker build -t ogauploader-grab .
docker run ogauploader-grab --concurrent 1 YOURNICKHERE
```

### Without Docker

```
pip install -r requirements.txt
python3 -c "import sysconfig,shutil; p=sysconfig.get_paths()['purelib']; \
  shutil.copy('_py310_compat.py', p); \
  open(p+'/_py310_compat.pth','w').write('import _py310_compat')"
run-pipeline --concurrent 1 pipeline.py YOURNICKHERE
```

### Optional: live outlinks submission to ArchiveTeam's URLs project

Unset by default -- outlinks stay sidecar/WARC-only. If this project is
ever registered with ArchiveTeam and issued its own backfeed key for the
URLs project's queue (see "Scope" above for what that key actually is and
why a real one can't be hardcoded here), set it to turn on live,
per-batch submission:

```
export OGA_URLS_BACKFEED_KEY="urls-the-real-key-archiveteam-issued-this-project"
```

Never set this to another project's real key (e.g. deviantart-grab's own,
visible in its public source) -- that submits this project's discovered
outlinks into a live production queue under someone else's project
identity, without authorization.

## Tests

```
pip install warcio zstandard
python3 tests/test_core.py tests/test_pipeline.py
```

Both fully offline (mocked HTML responses / stubbed seesaw). Run
`ogacore.py` directly against the live site to exercise the real network
path:

```
python3 -c "import ogacore; print(ogacore.archive_uploader('mattarityper', '/tmp/out', log=print))"
```

See `SUBMISSION.md` for the full reviewer brief.

## Other problems

This hasn't gone through ArchiveTeam's review process yet -- there is no
official channel for it. Open an issue here in the meantime.
