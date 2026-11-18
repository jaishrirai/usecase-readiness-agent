"""Offline demo with a scripted fake model. No LLM key needed.

Shows the readiness gate: the stakeholder cannot define failure, so the idea is returned.
Run: python scripts/demo_offline.py
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from agent_a import IntakeAgent  # noqa: E402
from agent_core import ModelReply, ScriptedModel, ToolCall  # noqa: E402


def sub(**f):
    return ModelReply(tool_calls=[ToolCall("c", "submit_intake", f)])


def say(t):
    return ModelReply(text=t)


SCRIPT = [
    ("Use AI to reduce churn for app users",
     [say("Thanks. What decision will this support, who makes it, which objective does it serve, "
          "and what should be different if it works?")]),
    ("Which app users get a retention offer. The Head of CRM decides. It supports repeat revenue. "
     "Fewer app users should leave each month. Today offers go to everyone and churn is about 4 percent. "
     "I believe targeting likely leavers will cut churn. The CRM team will target the top risk group weekly.",
     [sub(decision_supported="Which app users get a retention offer", decision_owner="Head of CRM",
          strategic_objective="Grow repeat revenue", desired_outcome="Fewer app users leave each month",
          current_state="Offers go to everyone; churn is about 4 percent",
          hypothesis="Targeting likely leavers will cut churn",
          expected_behaviour_change="CRM team targets the top risk group weekly"),
      say("Which KPI will show that it worked, and what result would you call a failure?")]),
    ("Customer Churn Rate. I am not sure how we would judge failure.",
     [sub(success_kpi="Customer Churn Rate"), say("What result would make you call this a failure?")]),
    ("Hard to say.", [say("I still need a failure definition. What result would count as a failure?")]),
    ("We have not agreed that.", [say("Without a failure definition I cannot continue. What result would count as a failure?")]),
    ("I do not know yet.", [say("Understood.")]),
]

agent = IntakeAgent(ScriptedModel([r for _, replies in SCRIPT for r in replies]))
for user, _ in SCRIPT:
    print(f"\nSTAKEHOLDER: {user}")
    result = agent.turn(user)
    print(f"AGENT [{result.stop_reason}]: {result.text}")
print(f"\nReadiness: {agent.state.record.readiness} | steps: {agent.session.steps_total} | status: {agent.state.record.status}")
