# Feedback round 1 — what changed, how to check it, what is left

Reviewer feedback received 2026-11-18. Work done on the local branch `feedback-round-1`
(not pushed), one commit per issue group. Issue drafts: [issues.md](issues.md).

## The eight points

| # | Reviewer said | What changed | Issue | How to check on the site |
|---|---|---|---|---|
| 1 | Removing demo data takes ~10 s; it should only clear the UI | The screen clears at once (optimistic), the request still runs because the data is in MongoDB. Every API response now carries `Server-Timing`, and Render's log shows the time per request. Seeding writes with 4 database calls instead of 112. Removal can no longer touch other visitors' data (sandbox). | F9, F8 | Click **Remove demo data**: the dashboard disappears immediately. DevTools → Network → `DELETE /api/demo` → Timing shows the server time. |
| 2 | The model JSON is visible — could someone hack this? | The block is now a paragraph in plain words with a small "Technical details" table; the library version is no longer published. The real hole behind the question was the open write API: fixed with a per-visitor sandbox, storage caps, rate limits and no `/docs` in production. | F7, F8 | Footer → **How are sleep stages estimated?** On Render (with `ENV=production`) `/docs` returns 404. |
| 3 | "See the README" — no link | The empty page shows the CSV columns, **Download a sample CSV**, a link to the full format and to the Samsung Health instructions. **Sample CSV** is also in the top bar. | F2 | Open the site in a private window (empty sandbox). |
| 4 | Loading is faster than removing | Same work as point 1. The cause on Render is still to be measured with the new timing (see "left for me"). | F9 | As in point 1. |
| 5 | How does a non-technical person read this? | One-sentence summary per night, Good / Could be better / Needs attention on each metric with one sentence each, a glossary, correlations as sentences, a forecast sentence, a Simple / Detailed switch. | F6 | Night detail; switch **Simple view / Detailed view** top right. |
| 6 | End before start: nothing happens | The browser checks the window and shows the message under the form; the server also rejects windows over 90 minutes. Every form now shows its own errors. | F3, F4 | Smart alarm: set the end before the start → red message under the form. |
| 7 | Steps only in steps of 100 | Any whole number; drinks and alcohol accept halves (matches the API). | F1 | Diary: type 5 or 105 steps → saves. |
| 8 | 10 days of 5 coffees, 5 alcohol, stress 5, 100 steps → "keep your routine" | Guideline rules read the diary directly (caffeine after 14:00, more than 14 alcohol units a week, frequent high stress, fewer than 5000 steps) plus a summary note; the page explains why personal patterns are not shown yet; "keep your routine" is gone. The scenario is a unit test and an API test. | F5 | Enter the scenario for several days → **From general guidelines** block. |

## Beyond the eight points

| Issue | What | Where |
|---|---|---|
| F10 | Staging model trained and tested on 29 real Apple Watch nights: accuracy 59%, κ 0.39 (simulator model on the same minutes: κ 0.08) | [docs/data/walch.md](../data/walch.md), ADR 005 |
| F11 | Morning "how rested" rating, compared with the sleep score after 7 rated mornings | Night detail, Insights |
| F12 | Diary shows the saved entry, "Same as the day before", 14-day strip, warning for a day without a night | Daily context |
| F13 | Weekly report in plain words, printable / save as PDF | Report section |
| F14 | Samsung Health export → one night as CSV, run locally | [docs/data/samsung-health.md](../data/samsung-health.md) |

Tests: 81 → 156, all green (`cd backend && pytest`).

## Left for me (Charlie) — the AI could not or should not do these

1. **Review every commit** on `feedback-round-1` line by line (AGENTS.md: I must be able to
   explain each line in week 15). `git log --oneline main..feedback-round-1`, then
   `git show <commit>` for each.
2. Create issues F1–F14 on GitHub from [issues.md](issues.md), push the branch (or split it
   into one branch per issue), open the PR(s) with `Closes #N`.
3. **Render → Environment:** add `ENV=production` and `COOKIE_SECURE=1`, then Manual Deploy.
   On first start the app drops the old indexes and deletes documents without an owner
   (log line "Removed N documents from before the visitor sandbox").
4. **Atlas:** change the role of `Sheepcounter_app` from `readWriteAnyDatabase` to `readWrite`
   on the `sheepcounter` database only.
5. **Measure F9:** before deploying, time `DELETE /api/demo` on the live site three times
   (DevTools → Network → Timing); after deploying, again, using the `Server-Timing` value.
   Put both into the issue.
6. Test the Samsung Health script on a real export (TODO in samsung-health.md).
7. Show the new Simple view to someone non-technical and write down where they got stuck
   (persona validation, `docs/product/personas.md`).
8. Fill in my own lines in the AI_LOG entry for this round (marked TODO(Charlie)).
9. Optional: delete `Downloads\sleep-accel-1.0.0\walch_csv` (the converted CSVs) once checked.

## Things the AI got wrong during the work (material for AI_LOG)

Found and fixed during the session, before handing the branch over:

- The headline used Python's `str.capitalize()`, which turned "dream (REM) sleep" into
  "dream (rem) sleep". Caught on a screenshot; fixed with a first-letter-only helper and a test.
- The first version of fast demo seeding used `bulk_write(ReplaceOne)`, which the test
  database (`mongomock`) does not support with the current PyMongo; replaced by
  `delete_many` + `insert_many`.
- The oxygen sentence said "stayed steady" next to a lowest reading of 89.9%; reworded to
  "no repeated dips", which is what the rule actually checks.
- A background conversion job on my computer was stopped when its shell ended; the
  conversion was rerun in the foreground.
- Switching the whole app to the real model would have broken the demo: on simulated nights it
  reads 35% of minutes as wake. Found by testing it on demo data before switching; demo
  nights keep the simulator model, documented in ADR 005.
