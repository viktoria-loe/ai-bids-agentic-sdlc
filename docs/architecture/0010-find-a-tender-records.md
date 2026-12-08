# 0010. Find a Tender releases become one record per opportunity

Status: accepted, 2026-12-07

## Context

Find a Tender publishes OCDS releases, while the assessor and evaluations read
tender records. Early notices give the team time to respond, and a mistaken
merge can lose an opportunity silently. Labels must follow a procurement across
its notices and weeks.

## Decision

- Keep opportunity notice types UK1 to UK4, including early notices; count
  other types and notices with no type separately. The matching document
  (its `id` is the release `id`) supplies `noticeType` and `datePublished`.
  Look in `tender.documents[]`, `planning.documents[]`,
  `awards[].documents[]` and `contracts[].documents[]`, in that order.
  Use the first matching document carrying a notice type; an untyped match
  must not hide a later typed match. If no typed match exists, use the first
  matching document for its date and count "no notice type".
  Use the release `date` when the document's publish date is missing.
  Older-regulation releases can have no notice type and are counted as such.
- A week is Monday 00:00 through the end of Sunday in `Europe/London`, using
  the publish instant converted from UTC, including British Summer Time.
- Within a file, keep the latest eligible release for each `ocid`. Then merge
  different ids only when both buyer and title match after case folding and
  whitespace normalization. Missing buyers do not establish a match. The
  later notice wins, including its `ocid`; count every release removed by
  either merge. Equal publish times are broken deterministically by id.
- A record's `id` is the `ocid`, and `source` is `find-a-tender`. Its
  description has the tender description followed by each numbered lot's
  title and description. It also has buyer, title, distinct main and additional
  CPV codes in first-occurrence order, value in pounds only, closing date,
  notice page URL and notice type. Source releases may repeat the same CPV
  code across items (public API check, 7 Dec 2026).
  The same mapping works without a week filter for individual notices and
  linked export rows.
- Count releases read, eligible and dropped releases by type before merging,
  releases published outside the week, merged releases and resulting records.
  Type counts cover the requested week; read equals kept plus dropped plus
  outside the week.
  Return records ordered by publish instant and then id.

Source: [feature #34](https://github.com/viktoria-loe/ai-bids-agentic-sdlc/issues/34),
grilling Q2–Q4 and Q7, 7 Dec 2026; release fields checked against the public
API and recorded in [ticket #72](https://github.com/viktoria-loe/ai-bids-agentic-sdlc/issues/72),
7 Dec 2026. Document locations corrected from the public API field check in
[ticket #93](https://github.com/viktoria-loe/ai-bids-agentic-sdlc/issues/93),
8 Dec 2026. See also the [Find a Tender API documentation](https://www.find-tender.service.gov.uk/Developer/Documentation).

## Options considered

- **Only tender notices, not early notices:** loses time to prepare, so UK1 to
  UK3 are retained alongside UK4.
- **Notice id as record id:** changes across releases, so labels cannot follow
  the procurement. The notice id still identifies the notice page.
- **UTC weeks:** simpler, but puts some notices in the wrong UK working week.
- **Fuzzy buyer/title matching or merging across files:** could silently lose
  distinct opportunities or alter other weeks. Matching is exact after
  normalization, and merging is confined to the current file.

## Consequences

- Week files contain one record per eligible tender, with stable procurement
  ids unless a different id wins the exact buyer/title merge.
- Different titles or buyers for the same opportunity are not merged across
  procurement ids; a person can inspect the counts and first real fetch.
- `tzdata` supplies the IANA time-zone database on Windows, where the standard
  library's `zoneinfo` cannot rely on system time-zone data (record 0007).

## How it is checked

Synthetic releases test selection, counts, deduplication, field mapping and
week boundaries without contacting the source (records 0003 and 0004).
