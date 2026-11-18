from agent_core import ModelReply, ToolCall

B1 = dict(decision_supported="Which app users get a retention offer", decision_owner="Head of CRM",
          strategic_objective="Grow repeat revenue", desired_outcome="Fewer app users leave each month")
B2 = dict(current_state="Offers go to everyone; monthly churn is about 4 percent",
          hypothesis="Targeting likely leavers will cut churn because offers reach the right users",
          expected_behaviour_change="CRM team targets the top risk group each week")
B3 = dict(success_kpi="Customer Churn Rate", failure_definition="No drop in churn after two quarters")
B4 = dict(in_scope="App users in the home market", out_of_scope="Store only customers",
          data_sources_needed=["app events", "loyalty transactions"], uses_pii=True,
          effort_size="M", business_unit="Customer")
B5 = dict(needed_by="2027-06-30", decision_frequency="weekly", value_horizon_years=3,
          value_assumptions={"low": 100000, "base": 250000, "high": 400000})
FULL = {**B1, **B2, **B3, **B4, **B5}


def said(d: dict) -> str:
    """What the stakeholder says for these answers: the answer text, in their own words."""
    parts = []
    for v in d.values():
        if isinstance(v, str):
            parts.append(v)
        elif isinstance(v, list):
            parts.extend(v)
        elif isinstance(v, dict):
            parts.append(" ".join(f"{k} {x}" for k, x in v.items()))
        else:
            parts.append(str(v))
    return ". ".join(parts) + "."


_n = [0]


def call(name, **args):
    _n[0] += 1
    return ModelReply(tool_calls=[ToolCall(f"c{_n[0]}", name, args)])


def sub(**fields):
    return call("submit_intake", **fields)


def say(text="ok"):
    return ModelReply(text=text)
