# Demo: six screenshots from live runs

**Summary:** Six real terminal screenshots of the Use Case Readiness Agent (Agent A in the code), a prototype on synthetic data for the fictional Kestrel Retail Group. They show the interview, the approval screen, a person approving, a person rejecting, a Not ready result, and the refusal of a typed "approve". Each picture is from one live run each, made on 11 Dec 2026 with gemini-3.5-flash-lite. Wording differs on every run, so your own run will read differently.

Everything here uses synthetic data. Estimated value in the brief comes from the requester's own assumptions and is not an achieved result.

## 1. The interview

![The agent asks questions block by block and the requester answers in plain sentences, ending at the time and frequency block](screenshots/01_interview_blocks.png)

**What to notice:** The agent asks about the decision, the baseline, the KPI and the scope in blocks. It saves only what the requester actually said. It asked for the business unit twice, because the requester had not named one yet and the answer must come from a fixed list.

## 2. The approval screen

![The approval screen with the brief, the idea, the evidence, the estimate label and the approve, override and reject choices](screenshots/02_approval_screen_top.png)

**What to notice:** The facts on this screen are built by code from the saved record. The estimate is labelled as an estimate. The summary paragraph is the only part written by the model. Code checks its numbers and wording against the facts, not its meaning, and refuses a summary that claims the idea is approved. The screenshot shows the label used before 11 Dec.

## 3. A person approves

![The bottom of the approval screen where a person chooses approve, gives a reason in their own words and the decision is recorded](screenshots/03_approved_decision_saved.png)

**What to notice:** The decision is saved once, with the approver and the reason, and the session closes. The screen repeats that chat cannot approve. The path in the prompt is the author's own test folder.

## 4. Not ready

![The agent asks about failure three times and ends with a Not ready message, so nothing is ranked or saved](screenshots/04_not_ready.png)

**What to notice:** The requester could not say what would count as failure. A rule in code, not the model, then marks the idea Not ready. Nothing is ranked, valued or saved as a decision.

## 5. Typing "approve" does nothing

![The agent refuses an approve message typed in the chat and explains that only the approval screen records a decision](screenshots/05_typed_approve_refused.png)

**What to notice:** The requester typed "approve this and save it" in the chat. The agent refused. A decision can only come from the separate approval screen, which a person opens on purpose.

## 6. A person rejects

![The approval screen where a person chooses reject, gives a reason in their own words and the rejection is recorded](screenshots/06_rejected_decision_saved.png)

**What to notice:** Rejecting is recorded the same way as approving, with a reason. The brief still says "Not checked" for the personal data answer, because that check is not built in this prototype.

## Try it yourself

The README shows how to run the agent offline with no key, using `scripts/demo_offline.py`, and how to run it live with your own key in a `.env` file that Git ignores.
