"""
TEST-ONLY fake AI. Used by the developers' automated tests when no real AI model
is available (MIGRATOR_BACKEND=mock). It answers from the answer key and makes
a deliberate mistake on some test cases so the self-correction logic is tested.
Never used in the real demo.
"""
import json
import re
import threading
import zlib

from . import config

KEY_RE = re.compile(r"\b[A-Z][A-Z0-9]{1,9}-\d+\b")


class MockLLM:
    model = "mock"

    def __init__(self):
        self.truth = {t["key"]: t for t in json.load(open(config.GROUND_TRUTH, encoding="utf-8"))}
        self.calls = {}
        self.lock = threading.Lock()

    def health(self):
        return {"running": True, "model_ready": True, "models": ["mock"], "model": "mock", "message": "mock"}

    def chat_json(self, system, user, schema, extra_messages=None, temperature=0.0):
        if "start_lines" in json.dumps(schema):
            return {"start_lines": []}
        if "explanation" in schema.get("properties", {}):          # AI Fix Assistant request
            return {"action": "Repeat steps 1 to 3 and record the result.",
                    "expected_result": "The result matches the expected result of step 3.",
                    "explanation": "(mock) Replaced the vague wording with a repeatable action and a checkable result."}
        text = user.split("<<<", 1)[-1]
        keys = [k for k in KEY_RE.findall(text) if k in self.truth and self.truth[k]["document"]]
        # the test's own key is the first key that is a test (not a requirement)
        t = next((self.truth[k] for k in keys), None)
        if t is None:
            return {"source_key": "", "name": "", "objective": "", "precondition": "", "priority_as_written": "",
                    "suggested_priority": "Normal", "status_as_written": "", "component": "", "labels": [],
                    "folder": "", "coverage": [], "steps": [], "vague_step_numbers": []}
        with self.lock:
            n = self.calls.get(t["key"], 0)
            self.calls[t["key"]] = n + 1
        steps = [{"action": s["action"], "test_data": s["data"], "expected_result": s["expected"]} for s in t["steps"]]
        if n == 0 and zlib.crc32(t["key"].encode()) % 10 == 0 and len(steps) > 2:
            steps = steps[:-1]          # deliberate first-attempt mistake -> self-check must catch it
        vague = [i + 1 for i, s in enumerate(t["steps"]) if s["action"].startswith(("Check that everything", "Do the usual", "Verify it", "Test the function"))]
        return {
            "source_key": t["key"], "name": t["name"], "objective": t["objective"],
            "precondition": t["precondition"], "priority_as_written": t["source_priority"] or "",
            "suggested_priority": t["priority"], "status_as_written": t["source_status"] or "",
            "component": t["component"], "labels": t["labels"], "folder": t["folder"].strip("/"),
            "coverage": t["coverage"], "steps": steps, "vague_step_numbers": vague,
        }
