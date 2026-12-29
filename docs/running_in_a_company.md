# Running the Use Case Readiness Agent inside a company (design only)

## Summary
- This is a half page design note. Nothing here is built or deployed.
- The Use Case Readiness Agent (Agent A in the code) today is a prototype on synthetic data for the fictional Kestrel Retail Group. The four rules in code stay the same in any setting: code decides readiness, engines calculate numbers, a human decision is saved once through a separate path, and evals use numbers from real runs.

## What would change
| Area | Prototype | In a company |
|---|---|---|
| Hosting | A command line chat on one laptop | A small internal web service behind single sign-on. The agent loop stays stateless. Session state sits in the database |
| Secrets | A `.env` file ignored by Git | A secrets manager. Keys are never in the repo, the image or the logs |
| Approval | A menu in the command line | Buttons in the team's chat tool that call the `decide` endpoint. The approver comes from the signed-in identity, never from message text. A typed "approve" still does nothing |
| Database | SQLite file | A managed relational database. The unique request id and the record hash check stay, so a decision is saved once |
| Tracing | One JSON line per event on disk, personal data masked | The same events sent to a log platform, masked before they leave the process, with a retention limit |
| Access control | An approver flag checked against settings | Roles from the company directory. The requester role cannot approve. Every decision keeps who, when and why |
| Data | Recorded KPI answers and a synthetic backlog | A live KPI service and the real backlog and capacity plan, after a privacy review of what the model may see |
| Cost | Caps per session for steps, tokens and cost | The same caps, plus a monthly budget alert per team and a model chosen from the eval tables |

## What would not change
- The model proposes and code disposes. The number tools take no inputs from the model.
- Eval scenarios run in CI on every change to the agent or the model, with the model name and date on every table.

## What I would test first
- Whether real stakeholders answer in the fixed five blocks, or whether the interview needs more room.
- Whether approvers read the facts panel and the "Stakeholder said" block before they decide.
