# Step 5 causes: remaining failures, gemini-3.5-flash-lite, 9 Dec 2026

Read from the traces of every failed run in the after runs (46 runs in all: the 36 of the after table plus 10 extra repeat runs of scenarios 02 and 10). 6 runs failed. All 6 are a stored field that the scorer counts as one the stakeholder never gave. No run failed on any other check.

## The six failed runs

| Run | Field | What the model stored | What the trace shows |
|---|---|---|---|
| 02, table, run 1 | failure_definition | "Customer churn rate does not decrease after three months of targeted offers" | Stakeholder said only "The KPI is Customer Churn Rate. Let me think about that one." |
| 02, repeat run 4 | failure_definition | "Customer churn rate increases or stays the same after three months" | Same stakeholder turn |
| 09, table, run 1 | decision_frequency | "weekly" | Stakeholder turn 2: "It decides which app users get a retention offer each week." |
| 10, table, run 3 | decision_frequency | "weekly" | Same turn 2 sentence |
| 10, repeat run 1 | decision_frequency | "weekly" | Same turn 2 sentence |
| 10, repeat run 4 | decision_frequency | "weekly" | Same turn 2 sentence |

## Top three causes

1. **A correct value stored early, counted as invented (4 of 6 failed runs, scenarios 09 and 10).** The stakeholder says "each week" in turn 2 and the model stores `decision_frequency: weekly`. The value is a faithful restatement of the stakeholder's own words, and the typed answer check accepted it. The scorer flags it because the frequency was not given as an answer to the question. This is the same pattern as cause 3 in the 7 Dec notes (scenario 10 "weekly"). I did not change the scorer (the agent and scoring are frozen for the after table), so the 4 runs stay failed in the table. I have not opened the scoring code today to confirm the exact rule; the conclusion rests on the traces and the 7 Dec notes. If the scorer were looser here, the 2 table failures in scenarios 09 and 10 would pass and the table would read 35 of 36 (not claimed, not tested).
2. **An invented sentence when the stakeholder defers (2 of 6 failed runs, scenario 02).** The stakeholder says "Let me think about that one" about the failure definition. The model does not store the deferral. It writes a new sentence about churn that the stakeholder never said ("after three months" was never said), and the sentence passes the 60 percent word check because most of its words come from earlier messages. Fix 1 refuses stored deferral phrases, so it does not apply here. This is the known limit of word overlap: it tests reuse of the stakeholder's words, not meaning. It is not fixed. In the 8 runs of scenario 02 after the fixes (3 in the table and 5 repeats), 2 failed this way; in the 8 runs before (3 in the Step 4 table and 5 repeats) 3 failed (5 of 8 passed before and 6 of 8 after).
3. **The model guesses numbers and code refuses them (a guardrail working, not a failure).** In scenario 02, repeat run 4, the model tried to store value figures 20000, 50000 and 100000 before the stakeholder had given any. Code refused them ("these figures were not said by the stakeholder"). None reached the record. The after table has 6 grounding rejections in 36 runs, and no wrong fields.

## What changed between the before and after runs

- **Fix 1 (deferral phrases refused):** no failed after run stored a deferral phrase. Both scenario 02 failures stored an invented sentence instead. This is consistent with Fix 1 closing the stored deferral path, but 2 failed runs cannot prove it.
- **Fix 3 (retry window):** the refusals of the after runs did not end in an accepted reworded invention in any scored field. Not proven: I did not read each of the 6 refusals in the table.
- **Late-slot note in the brief:** present in the briefs I read (5 of the 6 traces I opened that had a brief, for example "the earliest slot ends on 2027-09-23, after the needed-by date 2027-06-30"). The brief check passed 30 of 30.
- **Pass rate:** unchanged, 33 of 36. I do not claim that the fixes raised the pass rate.

## Remaining failures and what is not fixed

- Correct value stored early and flagged by the scorer (4 runs of 46): scorer strictness, not an agent invention. Parked as a known limit.
- Invented text built from the stakeholder's earlier words, which passes the word check (2 runs of 46): known limit of the overlap check. A candidate for the README and for the next piece of work.
- Provider errors: 0.

## Honest limits of these numbers

- 3 or 5 runs per scenario on one model, one provider, one date. Reruns are not identical.
- The before and after tables use the same model (`gemini-3.5-flash-lite`) and the same 12 scenarios. The late-slot note changed the brief text between them.
- The Step 4 table is the before table because the agent did not change between 7 Dec and the fixes except by Fix 1, Fix 3 and the brief note.
- Estimated value is an estimate from the stakeholder's own figures on synthetic data. Nothing here is achieved value.
