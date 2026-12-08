# Feedback round 1 — issue drafts

Reviewer feedback received on 2026-11-18 (eight points), turned into GitHub issues.
Create them in the course repository under the milestone **Feedback round 1 (Nov 2026)**.

GitHub numbers issues and pull requests together, so the real numbers are not known yet.
The drafts use the labels **F1–F14**; the commits on the `feedback-round-1` branch use the
same labels (`[F5] ...`). After creating the issues, put the real number into each PR
description as `Closes #N`.

| Label | Title | GitHub labels | Feedback point | Stage |
|---|---|---|---|---|
| F1 | Steps input only accepts multiples of 100 | bug, ux | 7 | 1 |
| F2 | Empty state mentions the README but has no link or sample CSV | ux, docs | 3 | 1 |
| F3 | Smart alarm shows no visible error when the end is before the start | bug, ux | 6 | 1 |
| F4 | Errors appear only in the top status bar, far from the form | ux | 6 | 1 |
| F5 | Recommendations ignore the daily context; "Keep your routine" with heavy habits | bug | 8 | 1–2 |
| F6 | Results need a plain-language explanation for non-technical users | ux, enhancement | 5 | 3 |
| F7 | Model info shows raw JSON and the library version | ux, security | 2 | 4 |
| F8 | Anyone can delete or flood data: no per-visitor data, no rate limit, open /docs | security | 2 (and 1) | 5 |
| F9 | Removing demo data takes ~10 s, longer than loading it | performance | 1, 4 | 6 |
| F10 | The sleep-stage model is trained and evaluated only on simulated data | enhancement | (README limitation 1) | 7 |
| F11 | Morning "how rested do you feel" rating (1–5) | enhancement | — | 8 |
| F12 | Diary: "same as yesterday", 14-day strip, warning for a day without a night | ux, enhancement | — | 8 |
| F13 | Weekly report in plain words, printable | enhancement | — | 8 |
| F14 | Import a night from an Apple Health export | enhancement | — | 8 |

---

## F1 — Steps input only accepts multiples of 100

**Reported:** entering 5 or 105 steps shows "Please enter a valid value. The two nearest valid
values are 0 and 100."
**Cause:** `step="100"` on `#ctx-steps` in `frontend/index.html`. The API accepts any whole
number 0–100000. Caffeine and alcohol had `step="1"` although the API accepts fractions.
**Done when:** any whole number of steps can be saved, half drinks/units can be saved, and the
form and the API agree.

## F2 — Empty state mentions the README but has no link or sample CSV

**Reported:** "See the README for the file format" — but there is no link.
**Cause:** plain text in `#empty`; also `sample_data/` is not copied into the Docker image, so
the sample file is not available on the live site.
**Done when:** the empty page shows the columns, a downloadable sample CSV and a link to the
full description; `GET /sample_night.csv` returns the file.

## F3 — Smart alarm shows no visible error when the end is before the start

**Reported:** an end time before the start time does "nothing".
**Cause:** the API does return 422 ("The window must end after it starts."), but the message
goes to the status line at the top of the page (see F4). There is also no upper limit on the
window length.
**Done when:** the browser checks the window before sending, the message appears under the
form, and the API rejects windows longer than 90 minutes.

## F4 — Errors appear only in the top status bar

**Cause:** `run()` in `app.js` writes every error to `#status`.
**Done when:** each form (import, alarm, diary) shows its own errors next to it; the status
line stays visible while scrolling.

## F5 — Recommendations ignore the daily context

**Reported:** 10 days of 100 steps, 5 caffeinated drinks after 14:00, 5 alcohol units and
stress 5 gave "No rule was triggered. Keep your routine."
**Cause:** no recommendation rule reads the diary directly. Diary values only reach the
advice through correlations, which need 14 nights and are skipped when a value never changes.
**Done when:** guideline rules fire for late caffeine, alcohol above 14 units a week, frequent
high stress and low activity; the page explains why personal patterns cannot be found yet;
the reviewer's scenario is a test.

## F6 — Plain-language explanation

**Reported:** "how could grandma interpret her results?"
**Done when:** each night starts with a one-sentence summary; the main metrics carry a
Good / OK / Low label with one sentence each; a glossary explains the terms; correlations are
written as sentences (statistics behind a "show" toggle); a Simple / Detailed switch hides
the technical charts.

## F7 — Model info shows raw JSON and the library version

**Done when:** `/api/model-info` returns a plain-language `summary_text` and no
`sklearn_version`; the footer shows the text, the numbers sit behind "Technical details".

## F8 — Anyone can delete or flood data

**Cause:** no authentication; all visitors share one data set; `/docs` offers "Try it out"
on every write endpoint; no rate limit.
**Done when:** every visitor gets an anonymous sandbox (cookie + `owner_id` on every
document); one visitor cannot see or delete another's data; write endpoints are rate-limited;
`/docs` is off in production; data expires after 7 days. Decision recorded in ADR 004.

## F9 — Removing demo data is slow

**Done when:** the screen clears immediately; server timing is visible (`Server-Timing`
header and log line); before/after timings are written into this issue.

## F10 — Real training data for the sleep-stage model

**Done when:** a script converts the Walch et al. Apple Watch + polysomnography dataset
(PhysioNet, ODC-By) into the app's CSV format; the model is evaluated per person
(GroupKFold) against baselines; the honest numbers are in the README; the data is not in git.

## F11 — Morning rating

**Done when:** a night can be rated 1–5 ("how rested do you feel"); insights show how the
rating relates to the sleep score once there are enough ratings.

## F12 — Diary convenience

**Done when:** "Same as yesterday" fills the form; a 14-day strip shows which days have an
entry; saving context for a day without a recorded night shows a hint.

## F13 — Weekly report

**Done when:** `GET /api/report/weekly` compares this week with the previous one in plain
words; the page can be printed or saved as PDF.

## F14 — Apple Health import

**Done when:** a local script turns one night from an Apple Health `export.xml` into the
app's CSV format (the full health history never leaves the computer); tested on a small
hand-made export.
