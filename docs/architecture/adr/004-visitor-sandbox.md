# ADR 004 — An anonymous sandbox per visitor, storage caps and rate limits

- **Status:** accepted
- **Date:** 2026-12-07
- **Deciders:** Charlie (solo project)

## Context

Since 2026-11-02 the app is public on Render, with no authentication. Feedback round 1
(2026-11-18) made the consequences concrete:

1. Every visitor shared one data set. "Remove demo data" deleted the synthetic nights of
   everyone looking at the site at that moment, and an imported night was visible to anyone.
2. FastAPI's `/docs` page offered "Try it out" on every write endpoint, so anyone could seed,
   import or delete without even opening the interface.
3. Nothing limited how often those endpoints could be called. A loop calling `/api/demo/seed`
   (28 nights, about 55 KB each) would fill the free 512 MB Atlas cluster in under an hour.

This was item 1 of `docs/architecture/critique.md`, which asked for an owner field and compound
unique indexes "before there is data to migrate".

## Decision

1. **Anonymous sandbox.** The first response to a browser sets a random UUID in an `HttpOnly`,
   `SameSite=Lax` cookie (`Secure` on Render). Every document gets `owner_id`, every query in
   `repository.py` filters on it, and a night of another visitor answers 404 (not 403, which
   would confirm it exists). Code: `owner.py`, `repository.py`.
2. **Compound unique indexes** `(owner_id, night_date)` and `(owner_id, date)`. The old
   single-field unique indexes are dropped at startup (`db.ensure_indexes`), and documents
   without an owner — unreachable from now on — are deleted (`db.remove_unowned`).
3. **Data expires** `DATA_TTL_DAYS` (7) after it was last saved, through a MongoDB TTL index
   on `expires_at`.
4. **Storage caps**: at most 120 nights per visitor and 5000 nights in total (`capacity.py`).
   Replacing a night with the same date is always allowed.
5. **Rate limits**, in memory, per minute: one number per client address and one for all
   clients together (`ratelimit.py`, values in `config.RATE_LIMITS`).
6. **No interactive docs in production**: `ENV=production` turns off `/docs` and
   `/openapi.json`.

## Alternatives considered

| Option | Why not (yet) |
|---|---|
| Real accounts (email + password, or OAuth) | The right end state, but it brings password storage, reset flows, sessions and personal data rules (PIPA in Korea). A semester prototype does not need to know who someone is — only to keep visitors apart. |
| A shared secret / admin key for write endpoints | Protects the database, but then no visitor can try the app, which is the point of the live demo. |
| `slowapi` for rate limiting | Works, but adds a dependency for about 40 lines of logic; AGENTS.md asks for a reason before adding packages. Worth revisiting if limits must be shared between several processes. |
| Rate limiting by cookie only | Free to bypass: drop the cookie and you are a new visitor. |
| Clearing the screen only, as the reviewer suggested for "Remove demo data" | The data lives in MongoDB; after a reload it would be back. The sandbox makes the server-side delete safe instead. |

## Consequences

**Good**

- "Remove demo data" can no longer touch anyone else's data; a visitor's imports are private
  to their browser.
- Storage is bounded no matter what a caller does: 5000 nights is about 275 MB, and the TTL
  index frees space within a week.
- Every rule is a constant in `config.py` and has a test in `tests/test_sandbox.py`.

**Bad**

- **This is isolation, not authentication.** Whoever has the cookie has the data. Clearing
  cookies or switching browsers starts an empty sandbox, and there is no way to get the old
  one back.
- **The client address can be faked.** Behind Render's proxy, uvicorn runs with
  `--proxy-headers --forwarded-allow-ips=*` and takes the *leftmost* `X-Forwarded-For`
  entry, which the caller controls. Someone determined can therefore spread requests over
  invented addresses. The total-per-minute limits and the storage caps are what still bound
  the damage; the per-address limit only stops honest mistakes and simple scripts.
- **Limits reset when the process restarts** and would not be shared between several
  processes. Render's free instance runs one.
- Data disappears after 7 days. For a demo that is a feature; for a real product it is not.

## Revisit when

Real users store real nights (then: accounts, and an ADR on personal-data handling), or the
app runs on more than one process (then: limits in a shared store such as MongoDB or Redis).
