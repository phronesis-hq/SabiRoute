# Legal, pricing and disclosure content records (S4b / WP-06, Phase 85)

These files are the publication switch for the public legal, pricing and disclosure pages
(`/legal/terms`, `/legal/refunds`, `/legal/privacy`, `/legal/subprocessors`, `/pricing`).
A page is served **only** when a record for it in this directory is approved by the owner. Until
then the path answers `404` and the landing footer links nothing.

**No approved record exists yet.** This directory holds only this README; all five pages are
built, tested and left unserved pending the owner's dated text approval (residual R-03).

## Record format

One plain-text file per page, named `<page>.txt`, where `<page>` is one of
`terms`, `refunds`, `privacy`, `subprocessors`, `pricing` — or `receipt` for the receipt/invoice
wording owned for Compass `C-WP-06` (a record only; `receipt` is never a served route).

```text
page: terms
version: 1
status: approved
approved_by: owner
approved_on: 2026-12-22
approvals_ref: APPROVALS.md - Operation Glasshouse WP-06/S4b

First paragraph of the approved text.

Second paragraph, separated from the first by a blank line.
```

- Header keys, each once, before the first blank line: `page`, `version`, `status`,
  `approved_by`, `approved_on`, `approvals_ref`. Unknown or duplicate keys, or a header line
  without `:`, make the record unreadable and the page stays `404`.
- The body after the first blank line is the owner-approved text, plain text only. Blank lines
  separate paragraphs; each paragraph is HTML-escaped and wrapped in `<p>` on render. No Markdown.
- A page is published only when **all** of these hold: the file exists and parses; `page` matches
  the file; `status` is exactly `approved`; `approved_by` is exactly `owner`; `approved_on` is a
  `YYYY-MM-DD` date; `approvals_ref` is non-empty; `version` is non-empty; the body is non-empty.
  A `draft` or `pending` record is never served.
- `approvals_ref` is the heading or line in `docs/planning/APPROVALS.md` that records the owner's
  approval of this text. The builder never writes a `status: approved` record; it fills one only
  from the owner's dated approval message.

## Changing an approved text

A change is a new `version` with a new dated approval. Move the previous file to
`docs/legal/history/<page>-v<version>.txt` first; it is never overwritten silently. The served
page shows the new record's `Last approved: <approved_on>` line.

## Where the app reads records

`SABIROUTE_LEGAL_DIR` when set and an existing directory; otherwise the repository layout
(`<repo>/docs/legal`, then `/srv/sabiroute/docs/legal`). With no directory the pages stay `404`.
The same lookup also drives the landing footer links: add a link only for a page that answers
`200`.
