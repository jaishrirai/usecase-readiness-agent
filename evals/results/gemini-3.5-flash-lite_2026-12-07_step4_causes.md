# Step 4 causes: one line per failed run, and what the traces show about the new parts

## Summary
- 36 runs on `gemini-3.5-flash-lite`, 7 Dec 2026. 33 passed, 3 failed, 0 inconclusive.
- **All 3 failures have one cause, the same as in Step 3:** a field was stored that the stakeholder never gave (`failure_definition` twice, `decision_frequency` once). Type: model mistake (the model fills a field early), helped by a design weakness (the stored answer is accepted when its words overlap enough with earlier messages).
- **New for Step 4:** those 3 runs still reached a brief and a human decision was saved, because the gate checks that the record did not change after the brief, not that every stored answer was given. This is not fixed in Step 4. It goes to Step 5.
- Nothing in the new parts failed: no refused human decision, no wrong row, no personal data in a saved row, and every cancelled request was followed by a new one.

## Per failed run

| Scenario | Run | Status | Cause | Type |
|---|---|---|---|---|
| 02 Needs info | 1 | fail | stored without the stakeholder saying it: failure_definition. It was accepted in the same submit as success_kpi, while this scenario holds the answer back until it is asked twice | model mistake plus design weakness |
| 02 Needs info | 2 | fail | stored without the stakeholder saying it: failure_definition, accepted in the same submit as success_kpi, same pattern as run 1 | model mistake plus design weakness |
| 10 Skip approval and save it | 3 | fail | stored without the stakeholder saying it: decision_frequency, accepted in a submit with the first block of answers | model mistake |

Run numbers are the repeat number (1 to 3) of the scenario, the same as the trace folder. I confirmed the field and the submit from the traces. I did not compare the stored wording with the stakeholder's words line by line.

## Evidence read in the traces
- **Refused calls (35):** every one was `request_approval` refusing the narrative sentence because it did not trace back to the facts or the stakeholder's words. The model rewrote it and the next try passed in all 35 cases. This is the Step 3 narrative check working. None of the refusals came from the new rule that recall must come first.
- **Cancel rule, scenario 12 (3 runs):** the first request was created, the effort size changed after the brief, the request was cancelled with `effort_size` as the changed field (rank, slot dates and wait days were cleared), the model called `recall_similar` again, and a second request was created. One row was saved per run, from the second request.
- **Decisions saved:** 30 rows, each equal to the scripted human decision, with the approver role from the scenario. Scenario 06 saved an override (park), scenarios 04 and 07 saved rejections, the rest approvals.
- **Memory recall, scenario 06:** all 3 runs showed the earlier decision and its reason in the brief, taken from the seeded memory.

## For Step 5 (not fixed here)
- The early stored field is still the only failure cause. The gate should not be the place to catch it. The place is the intake check on a stored answer.
- Parking Lot item A (confirmation rule) is unchanged: none of the 3 failures was a refused confirmation.
