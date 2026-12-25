# ModDB page source

Three pages go live on ModDB. They share almost all of their text, so the text
lives once and the pages are generated.

```bash
pwsh -File docs/moddb/Build-ModdbPages.ps1
```

Then paste the file from `out\` into the **HTML / source view** of the ModDB
editor — the WYSIWYG view will mangle it. ModDB is not a source of truth;
these files are.

## Layout

| File | What it is |
| --- | --- |
| `content.en.html` | Every section, English. Edit here. |
| `content.uk.html` | Every section the bilingual pages need, Ukrainian. Edit here. |
| `pages.psd1` | Which sections each page carries, in which languages. |
| `Build-ModdbPages.ps1` | Assembles `out\`, and runs the checks below. |
| `out\page-mod.html` | → [Mod profile](https://www.moddb.com/mods/xrrazom-stalker-anomaly-co-op). Description half, EN then UA. |
| `out\page-file.html` | → [Full Bundle download](https://www.moddb.com/mods/xrrazom-stalker-anomaly-co-op/downloads/xrrazom-stalker-anomaly-co-op-10). Setup half, EN then UA. |
| `out\page-slim.html` | → [Slim addon](https://www.moddb.com/mods/stalker-anomaly/addons/xrrazom-stalker-anomaly-co-op-full-bundle-12). Everything, one post, English only. |

`out\` is generated and gitignored — never edit it, the next build overwrites it.
Build before you paste; the sources are what gets reviewed.

A section is a `<!-- #id -->` marker and everything up to the next marker.
Anything before the first marker is the file's own comment. Sections carry their
own leading `<hr>`, so assembly is plain concatenation; the script only inserts
the `<hr><hr>` that separates a bilingual page's two language blocks.

## Adding or changing content

Edit the section in `content.en.html`, and its twin in `content.uk.html` if the
page is bilingual. Rebuild. Nothing else references the text.

To add a section, write it in both content files and name it in the page's
`Sections` list in `pages.psd1` — order in that list is order on the page.

Only **Requirements** genuinely differs between pages: `#req-full` lists the
bundled optional mods, `#req-slim` points at the Full Bundle instead. Everything
else is either shared verbatim or a per-page header (`#header-mod`,
`#header-file`, `#header-slim`), which is where each page's cross-link to the
others lives.

## What the build checks

Run with `-Check` to verify without writing; it exits non-zero on failure, so it
works as a pre-commit gate. `-Page <name>` builds a subset.

- a page names a section the language it uses doesn't define — **error**
- a section is defined but no page uses it — **warning**
- an output has unbalanced `blockquote`/`ul`/`ol`/`li`/`p`/`div` — **error**
- an output contains an HTML comment — **error**. ModDB renders comments as
  plain text, so only the source preamble and the section markers may hold one

It cannot check translation *accuracy*, only that the structure matches.

## Slim vs Full Bundle

Slim ships co-op, the two networking DLLs, the xAGNA animations and the optional GAMMA grass fix. Full adds
MCM, FDDA and the UA translation + voices. Same binaries in both — Slim is a
smaller download, not a different build.

The pages deliberately carry **no** Slim-vs-Full compatibility caveat. What has
to match is the installed mod set, and Installation already says that in the
general form that covers every mod, not just the bundled ones. Don't re-add a
per-mod exception here.

## Changelog section

`#changelog` is on **page-slim only**. The mod profile renders its own Articles
block right below the description, so a link list there would duplicate it; the
Slim addon sits on the Anomaly profile and gets no such block, so it needs one.

It links the ModDB news articles. Add each new release above the previous one:

- [v1.4 — Animations, stability and more mods](https://www.moddb.com/mods/xrrazom-stalker-anomaly-co-op/news/xrrazom-v14-animations-stability-and-more-mods)
- [v1.3 — Mods support](https://www.moddb.com/mods/xrrazom-stalker-anomaly-co-op/news/xrrazom-v13-mods-support)
- [v1.2 — Rescue, money transfer and fixes](https://www.moddb.com/mods/xrrazom-stalker-anomaly-co-op/news/xrrazom-v12-rescue-money-transfer-and-fixes)
- [v1.1 — Major bug-fixing](https://www.moddb.com/mods/xrrazom-stalker-anomaly-co-op/news/xrrazom-version-11-major-bug-fixing)

The articles live on the **mod** profile, not the addon, so the links are
absolute.

## Ukrainian text

`content.uk.html` quotes menu names from the in-game locale
(`xrRazom/gamedata/configs/text/ukr/ui_xrrazom.xml` — cp1251, read it with
`iconv`). When a setting is renamed in the game, rename it here too, or the
guide sends players looking for a label that no longer exists.

## Image assets to make

None are required — the pages read correctly without them. Ordered by how much
each one buys. Add the markup to the content files once the asset exists; never
leave a placeholder comment for it.

| Asset | Size | Where |
| --- | --- | --- |
| Trailer video | — | Top of `#header-mod` and `#header-slim`: `<iframe src="//www.youtube.com/embed/<id>" width="600" height="338" frameborder="0" allowfullscreen></iframe>`. |
| Logo banner | ~600×200 | Top of page, above the tagline. |
| Section header banners | 444×39 | One per `<h2>`. This is the Screen Space Shaders trick — baked text images instead of headings. Biggest visual jump, most work. |
| Donate buttons | 285×72 | Monobank + Donatello, in Support the project. |
| Screenshots | 1920×1080 | Two per section, `width="49%"` puts them side by side. |

Upload to the mod profile (**Add media**) first, then reference the resulting
`media.moddb.com` URL. The mod profile currently has no media at all, which is
also why the addon has no thumbnail anywhere on the site.

## Tags ModDB keeps

Verified against the Screen Space Shaders and Atmospherics pages:
`hr`, `h2`, `h3`, `blockquote`, `ul`/`ol` (nested), `strong`, `em`, `u`,
`div class="center" style="text-align: center;"`, `img` with `width`/`height`
(`width="49%"` for a side-by-side pair), `iframe //www.youtube.com/embed/<id>`,
`a` with `target`/`rel`.

`<style>` blocks are stripped. Don't attempt `<table>`.
