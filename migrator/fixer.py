"""
AI Fix Assistant: suggest a corrected version of one problem step.

Used for flagged steps that are vague ("Test the function again." / "No problem.")
or have no expected result. The AI only SUGGESTS - a person accepts or rejects.
"""
from .llm import get_client

FIX_PROMPT = """You help a test engineer improve ONE step of a manual test case.
The step is flagged because it is {problem}.
Rewrite only that step so a tester can execute it and clearly verify the result.

RULES
1. Keep the same intent as the original step and the rest of the test case.
2. Use only information found in the test case (name, objective, precondition, other steps).
   Never invent numbers, limits or names. If a value is unknown, write a placeholder in angle
   brackets, for example <expected value>.
3. action: one clear instruction. expected_result: one observable, checkable result.
4. explanation: one short sentence saying what you improved.
Return JSON only."""

FIX_SCHEMA = {
    "type": "object",
    "properties": {
        "action": {"type": "string"},
        "expected_result": {"type": "string"},
        "explanation": {"type": "string"},
    },
    "required": ["action", "expected_result", "explanation"],
}

PROBLEMS = {
    "vague_step": "too vague to execute or verify",
    "missing_expected": "missing its expected result",
}


def suggest_fix(case: dict, step_number: int, problem: str):
    """Return {'action', 'expected_result', 'explanation'} for the given 1-based step."""
    steps = case.get("steps", [])
    if not 1 <= step_number <= len(steps):
        raise ValueError("Step number out of range")
    lines = [f"Name: {case.get('name', '')}",
             f"Objective: {case.get('objective', '')}",
             f"Precondition: {case.get('precondition', '')}",
             "Steps:"]
    for i, s in enumerate(steps, 1):
        mark = "   <-- FIX THIS STEP" if i == step_number else ""
        data = f" (test data: {s['test_data']})" if s.get("test_data") else ""
        lines.append(f"{i}. Action: {s['action']}{data} | Expected: {s['expected_result'] or '(missing)'}{mark}")
    llm = get_client()
    result = llm.chat_json(FIX_PROMPT.format(problem=PROBLEMS.get(problem, "unclear")),
                           "\n".join(lines) + f"\n\nRewrite step {step_number}.", FIX_SCHEMA, temperature=0.2)
    return {
        "action": (result.get("action") or steps[step_number - 1]["action"]).strip(),
        "expected_result": (result.get("expected_result") or "").strip(),
        "explanation": (result.get("explanation") or "").strip(),
        "original": steps[step_number - 1],
    }
