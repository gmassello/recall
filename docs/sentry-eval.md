# Agent eval: before and after the Sentry-driven fixes

Every seeded ticket (12) run 3 times through the agent on each version, with
nothing saved, Gemini (`gemini-flash-latest`, served as `gemini-3.8-flash`) and
Sentry Agent Tracing on (`SENTRY_ENVIRONMENT=eval`, `SENTRY_RELEASE=recall@<sha>`).
Raw rows: [`sentry-eval.csv`](sentry-eval.csv). Script: `backend/scripts/eval_tickets.py`.

- **before** = `e0b48b6`: tracing only.
- **after** = `190bbd7`: last turn forced to `submit_diagnosis`, tools not offered
  on that turn are not run, `query_incidents` capped at 10 rows, and the turn after
  two empty lookups becomes the final one.

"ok" means: TKT-001 surfaces `INC-007`, TKT-006 surfaces `INC-015`, the
no-precedent tickets (TKT-003, TKT-004, TKT-007, TKT-009) close with confidence
≤ 0.3, and every other ticket gets a diagnosis.

## Totals (36 runs per version)

| | before | after | change |
|---|---|---|---|
| ok | 31/36 | 36/36 | |
| runs with no diagnosis | 5 | 0 | |
| model turns (mean) | 4.0 | 3.4 | −15% |
| tool calls (total) | 112 | 87 | −22% |
| input tokens (total) | 271K | 203K | −25% |
| output tokens (total) | 35.6K | 28.6K | −20% |
| seconds (mean) | 20.4 | 17.0 | −17% |

Sentry estimated $0.60 for the 72 runs together.

## Per ticket (mean of 3 runs)

| ticket | case | before ok · turns · input · s | after ok · turns · input · s |
|---|---|---|---|
| TKT-001 | quality beats distance | 1/3 · 6.0 · 18.0K · 43 | 3/3 · 5.7 · 14.5K · 33 |
| TKT-002 | | 3/3 · 3.0 · 3.9K · 13 | 3/3 · 2.3 · 2.6K · 13 |
| TKT-003 | no precedent | 3/3 · 5.3 · 9.2K · 23 | 3/3 · 3.0 · 1.7K · 11 |
| TKT-004 | no precedent | 0/3 · 6.0 · 6.7K · 25 | 3/3 · 3.3 · 2.4K · 14 |
| TKT-005 | | 3/3 · 3.0 · 3.7K · 16 | 3/3 · 3.0 · 3.8K · 15 |
| TKT-006 | superseded chain | 3/3 · 2.7 · 3.1K · 12 | 3/3 · 2.3 · 2.6K · 12 |
| TKT-007 | expired knowledge | 3/3 · 5.0 · 12.3K · 24 | 3/3 · 5.3 · 12.3K · 28 |
| TKT-008 | no service | 3/3 · 5.3 · 17.4K · 34 | 3/3 · 4.3 · 10.6K · 26 |
| TKT-009 | no precedent in family | 3/3 · 4.3 · 8.0K · 20 | 3/3 · 5.0 · 10.4K · 23 |
| TKT-010 | | 3/3 · 2.7 · 3.0K · 12 | 3/3 · 2.3 · 2.4K · 11 |
| TKT-011 | | 3/3 · 2.3 · 2.6K · 11 | 3/3 · 2.0 · 1.9K · 8 |
| TKT-012 | | 3/3 · 2.3 · 2.4K · 12 | 3/3 · 2.3 · 2.5K · 12 |

## What it says

- The five failures before were all **turn-limit endings**: TKT-001 twice (it had
  already found `INC-007`) and TKT-004 three times. None remain.
- The early close pays off where memory is truly empty (TKT-003, TKT-004).
- It does not fire on TKT-007 and TKT-009: their searches come back with
  neighbouring incidents, not `[]`, so the agent still reads and discards them.
  Those two, TKT-001 and TKT-008 are now the expensive tickets.

## One empty lookup instead of two

In the "before" traces, a search that followed an empty one never found the
cause: it only happened on TKT-003 and TKT-004, where the first search filtered by
`software-phone` (no incidents) and the next one, unfiltered, brought back
unrelated incidents. So the same 36 runs were repeated with
`AGENT_CLOSE_AFTER_EMPTY=1` (version `after-1`, release `recall@after-1`), and 1
is now the default.

| | after (2) | after-1 (1) |
|---|---|---|
| ok | 36/36 | 36/36 |
| model turns (mean) | 3.4 | 3.4 |
| input tokens (total) | 203K | 214K |
| seconds (mean) | 17.0 | 20.5 |
| TKT-003 turns · input | 3.0 · 1.7K | 2.0 · 1.0K |
| TKT-004 turns · input | 3.3 · 2.4K | 2.0 · 1.0K |

The saving is real on the no-precedent tickets (about 6K tokens over the 6 runs)
but smaller than the run-to-run noise on the tickets the rule never touches
(TKT-001, TKT-002 and TKT-007 spent more this time), so the totals do not show it.

## Was the evidence enough?

The `ok` column mixes two things: whether the agent had a precedent to lean on,
and whether its confidence matched that. The `evidence` column splits them, from
columns the CSV already has (`backend/scripts/eval_tickets.py --rescore`, no
model calls). A ticket has evidence when the run cited its precedent
(`PRECEDENT` in the script; TKT-003, TKT-004, TKT-007 and TKT-009 have none), and
"confident" means confidence above 0.3.

| | supported | honest | overconfident | underconfident |
|---|---|---|---|---|
| before | 22 | 12 | 0 | 2 |
| after | 21 | 12 | 0 | 3 |
| after-1 | 21 | 12 | 0 | 3 |

- **No run turned a weak match into a confident answer**, before or after the
  forced last turn: TKT-007 and TKT-009 cite a neighbouring incident every time,
  always at 0.1–0.15.
- **Every underconfident run is TKT-001.** It cites `INC-007` (a counterfeit
  charger) but answers at 0.0–0.2. The `submit_diagnosis` arguments in the
  Sentry trace say why: the agent read the past chargers, jacks and ribbons and
  found none caused by a power outage, so it called it "no precedent for this
  exact failure". The two "before" ones are the runs that ended with no diagnosis.

## When the lookup fails

"Nothing similar in memory" and "memory could not be read" both end with a
low-confidence answer, so the traces have to tell them apart. `--fail-lookups`
makes every lookup raise `TimeoutError`; TKT-003 (no precedent) and TKT-006 (has
one) ran 3 times each, before and after the change.

| | fail-before | fail-after |
|---|---|---|
| ok (confidence ≤ 0.3) | 6/6 | 6/6 |
| model turns (mean) | 5.0 | 3.0 |
| input tokens (mean) | 3.6K | 2.0K |
| seconds (mean) | 12.4 | 9.7 |

- **Before**, the agent kept retrying and mixed both cases: "Memory lookups timed
  out and returned no relevant past repair records or precedents".
- **After**, two failed lookups make the next turn final with `LOOKUP_FAILED`
  appended to the prompt, and every answer says only that memory could not be
  read: "Memory could not be read: the lookups failed due to timeouts."
- In Sentry each failed lookup is an `execute_tool` span in error, and the root
  span carries `recall.failed_lookups` and `recall.close_reason = lookup_failed`,
  next to `empty_memory` for a real empty result.

## A search filtered to the wrong service

With one empty lookup closing the run, a ticket filed under the wrong service
answers "no precedent" even when the cause is in memory under another one. To
measure it, `--misfile TKT-006=software-laptop` runs TKT-006 under a service with
no incidents (the ticket in the database is untouched; its precedent is still
`INC-015`). Three rules, 3 misfiled runs plus the usual 36 each:

| | one empty lookup closes (`after-1`) | filtered empty never closes (`after-narrow`) | one wider search, then answer (`after-widen`) |
|---|---|---|---|
| misfiled TKT-006 | 0/3, no `INC-015` | 3/3 | 3/3, 3 turns |
| ok, usual 36 | 36/36 | 36/36 | 36/36 |
| input tokens (total) | 214K | 269K | 175K |
| model turns (mean) | 3.4 | 3.8 | 3.0 |
| TKT-003 turns · input | 2.0 · 1.0K | 6.0 · 10.8K | 3.0 · 2.8K |
| TKT-004 turns · input | 2.0 · 1.0K | 5.3 · 7.9K | 3.0 · 2.7K |

- `after-narrow` fixed the misfiled ticket but brought the no-precedent tickets
  back to rephrasing: the unfiltered search always returns some unrelated
  incident, so it is never empty and nothing closes. Its rows were lost with a
  temporary folder; the numbers above were read before that.
- `after-widen` is the rule kept: an empty lookup filtered by service does not
  count, the next unfiltered lookup is the last one whatever it returns, and the
  run closes with `recall.close_reason = widened_search`
  (`recall.narrow_empty_results` counts the filtered empties). It pays one turn
  and about 1.8K tokens on TKT-003 and TKT-004 to stop missing a misfiled
  precedent; the lower total is mostly run-to-run noise on other tickets.
