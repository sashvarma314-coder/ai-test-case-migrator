"""Zephyr Scale validation rules (deterministic Python checks around the AI)."""
from migrator.models import Step, TestCase
from migrator.zephyr import validate


def good_case(**kw):
    c = TestCase(name="Verify cold boot", priority="Normal", status="Draft", folder="/Power/Boot",
                 labels=["power", "dvt"], coverage=["ORN-103"], steps=[Step("Press power", "", "Device boots")])
    for k, v in kw.items():
        setattr(c, k, v)
    return c


def codes(case):
    return {i.code for i in validate(case)}


def test_valid_case_has_no_errors():
    assert validate(good_case()) == []


def test_invalid_values_are_caught():
    assert "zephyr_name" in codes(good_case(name=""))
    assert "zephyr_priority" in codes(good_case(priority="Urgent"))
    assert "zephyr_status" in codes(good_case(status="Done"))
    assert "zephyr_folder" in codes(good_case(folder="Power/Boot/"))
    assert "zephyr_label" in codes(good_case(labels=["two words"]))
    assert "zephyr_coverage" in codes(good_case(coverage=["not a key"]))
    assert "zephyr_steps" in codes(good_case(steps=[]))
