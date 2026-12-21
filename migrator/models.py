"""Data structures shared by every part of the tool."""
from dataclasses import asdict, dataclass, field
from typing import List, Optional


@dataclass
class Step:
    action: str = ""
    test_data: str = ""
    expected_result: str = ""


@dataclass
class Issue:
    code: str            # e.g. "missing_expected"
    severity: str        # "error" (blocks import) | "warning" (needs review) | "info"
    message: str
    step: Optional[int] = None   # 1-based step number, if the issue is about a step


@dataclass
class TestCase:
    """One test case, already mapped to Zephyr Scale fields."""
    name: str = ""
    objective: str = ""
    precondition: str = ""
    priority: str = ""            # Zephyr value: High / Normal / Low
    status: str = ""              # Zephyr value: Draft / Approved / Deprecated
    component: str = ""
    labels: List[str] = field(default_factory=list)
    folder: str = ""
    coverage: List[str] = field(default_factory=list)
    steps: List[Step] = field(default_factory=list)
    source_key: str = ""          # original Xray / document test key
    # --- traceability and review information
    source_document: str = ""
    source_text: str = ""
    priority_as_written: str = ""
    status_as_written: str = ""
    priority_source: str = ""     # "document" | "ai_suggestion" | "default"
    issues: List[Issue] = field(default_factory=list)
    method: str = ""              # "ai" | "rule-based"
    attempts: int = 0
    seconds: float = 0.0
    reviewed: bool = False
    reviewed_by: str = ""         # signed-in person who marked the test case as reviewed
    ai_fixes: int = 0             # number of AI-suggested fixes a reviewer accepted
    human_fixes: int = 0          # number of fixes a reviewer wrote by hand (after rejecting the AI)
    fix_log: List[dict] = field(default_factory=list)   # audit trail: who changed which step, before/after

    def to_dict(self):
        return asdict(self)

    @staticmethod
    def from_dict(d):
        d = dict(d)
        d["steps"] = [Step(**s) for s in d.get("steps", [])]
        d["issues"] = [Issue(**i) for i in d.get("issues", [])]
        known = TestCase.__dataclass_fields__.keys()
        return TestCase(**{k: v for k, v in d.items() if k in known})
