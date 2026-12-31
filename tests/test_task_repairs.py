"""A correct result of these tasks passes, and wrong ones still fail. No org is contacted."""
import ast
import json
import re
import string
import types
import unicodedata
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List

import pytest

SCUBA = Path(__file__).resolve().parents[1]
FILES = ["test_zero_shot.json", "test_demo_aug.json"]
TASKS = {name: {t["task_id"]: t for t in json.loads((SCUBA / "data" / name).read_text())} for name in FILES}
ZERO = TASKS["test_zero_shot.json"]


class _NoPandas:
    isna = staticmethod(lambda value: value is None)


def _method(filename, name, folder="phases/evaluation", **extra):
    source = SCUBA / "scuba" / folder / filename
    method = next(n for n in ast.walk(ast.parse(source.read_text())) if isinstance(n, ast.FunctionDef) and n.name == name)
    space = {"types": types, "Any": Any, "Dict": Dict, "List": List, "pd": _NoPandas, "re": re, "unicodedata": unicodedata, **extra}
    exec(compile(ast.Module(body=[method], type_ignores=[]), str(source), "exec"), space)
    return space[name]


def _score(milestones):
    return round(sum(m["weight"] for m in milestones if m["is_success"]), 2)


def _records(*records):
    return types.SimpleNamespace(records=list(records))


@pytest.mark.parametrize("name", FILES)
def test_instruction_and_expected_answer_agree(name):
    def query(task_id):
        return TASKS[name][task_id]["query"].split("## Your ultimate task")[-1]

    def truth(task_id):
        return TASKS[name][task_id]["ground_truth_dict"]

    for i in (1, 2, 3, 4):
        assert "lookup field's field-level security" in query(f"admin_018_00{i}")  # the grader reads the field's permissions
        assert f"named {truth(f'admin_018_00{i}')['related_object']}" in query(f"admin_018_00{i}")  # and finds it by this name
    for task_id in ("admin_018_002", "admin_018_003"):  # Customer Portal User (Chatter Free) cannot see the field
        assert "Contract Manager and Standard User" in query(task_id) and "Portal" not in query(task_id)
        assert truth(task_id)["comma_separated_profile_list"] == "ContractManager, Standard"
    assert truth("sales_001_003")["company_name"] == "Greentrail Logistics" and "Greentrail Logistics" in query("sales_001_003")
    assert "Lead Source set to Other and Rating set to Warm" in query("sales_003_004")
    assert '"Closed - Incomplete".' in query("admin_031_003")  # no full stop inside the new value
    assert '"Silver Members"' in query("sales_007_004") and '"Golden Members"' in query("sales_007_004")
    assert f'queue name "{truth("service_001_001")["queue_name"]}"' in query("service_001_001")
    assert "status to escalated" in query("service_004_002") and truth("service_004_002")["new_status"] == "Escalated"
    assert truth("service_007_003")["milestones"][0]["criteria"] == [["Case.ContactEmail", "contains", "salesforce"]]
    for task_id in ("admin_031_003", "admin_035_002", "service_001_001", "service_011_001"):
        assert truth(task_id) == ZERO[task_id]["ground_truth_dict"]


def test_new_queue_name_is_free_in_the_starting_org():
    names = {g.get("DeveloperName", "").lower() for g in json.loads((SCUBA / "scuba/prerequisites/data/bulk_data/Group.json").read_text())}
    assert "shoe_case_support" in names  # the old name was taken before the task began
    assert ZERO["service_001_001"]["ground_truth_dict"]["queue_name"].lower() not in names


def test_seeded_account_has_the_spelling_of_the_task():
    seeded = {a["Name"] for a in json.loads((SCUBA / "scuba/prerequisites/data/bulk_data/Account.json").read_text())}
    assert ZERO["sales_001_003"]["ground_truth_dict"]["company_name"] in seeded


@pytest.mark.parametrize("label, api_name, passes", [
    ("Closed - Incomplete", "Closed - Not Converted", True), ("Closed - Incomplete", "Closed - Incomplete", True),
    ("Closed - Not Converted", "Closed - Not Converted", False), ("Closed - Not Converted", "Closed - Incomplete", False),
])
def test_picklist_rename_is_graded_by_the_label(label, api_name, passes):
    values = [(v, v) for v in ("Open - Not Contacted", "Working - Contacted", "Closed - Converted")] + [(label, api_name)]
    info = types.SimpleNamespace(metadata={"StandardValueSet": {"standardValue": [
        {"label": shown, "fullName": full, "default": str(i == 0).lower()} for i, (shown, full) in enumerate(values)]}})
    grade = _method("milestone_evaluator_admin_new.py", "evaluate_template_picklist_administration_actions")
    truth = ZERO["admin_031_003"]["ground_truth_dict"]
    assert _score(grade(None, {"picklist_info": [info]}, **truth)) == (1 if passes else 0.2)
    del info.metadata["StandardValueSet"]["standardValue"][0]
    assert _score(grade(None, {"picklist_info": [info]}, **truth)) < 1


def test_picklist_tasks_without_the_flag_still_compare_api_names():
    info = types.SimpleNamespace(metadata={"StandardValueSet": {"standardValue": [{"label": "New", "fullName": "Old", "default": "true"}]}})
    grade = _method("milestone_evaluator_admin_new.py", "evaluate_template_picklist_administration_actions")
    assert _score(grade(None, {"picklist_info": [info]}, comma_separated_values="Old", default_value="Old")) == 1
    assert _score(grade(None, {"picklist_info": [info]}, comma_separated_values="New", default_value="New")) == 0
    assert [t for t, x in ZERO.items() if "compare_labels" in x["ground_truth_dict"]] == ["admin_031_003"]


@pytest.mark.parametrize("parents, passes", [
    ({}, True), ({"Customer Support, North America": None}, False),
    ({"Customer Service Agent": "Customer Support, North America"}, False), ({"Customer Support, New York": None}, False),
])
def test_role_hierarchy_keeps_the_existing_parent(parents, passes):
    tree = {"Customer Support, North America": "SVP, Customer Service & Support",
            "Customer Support, New York": "Customer Support, North America",
            "Customer Service Agent": "Customer Support, New York", **parents}
    roles = _records(*({"Name": n, "ParentRole.Name": p} for n, p in tree.items()))
    grade = _method("milestone_evaluator_admin_new.py", "evaluate_template_define_role_hierarchy")
    assert (_score(grade(None, {"roles": roles}, **ZERO["admin_035_002"]["ground_truth_dict"])) == 1) is passes


@pytest.mark.parametrize("emails_members, passes", [(False, True), ("false", True), (True, False), ("true", False)])
def test_queue_task_checks_that_members_get_no_mail(emails_members, passes):
    role = "Customer Support, North America"
    data = {
        "queue_check": _records({"Email": "support.shoe@papaltd.com", "DoesSendEmailToMembers": emails_members}),
        "object_type_check": _records({"SobjectType": "Customer"}), "member_check": _records({"UserOrGroup.Name": role}),
        "role_related_id": _records(), "role_check": _records(),
    }
    grade = _method("milestone_evaluator_service.py", "evaluate_template_create_queue_with_members")
    truth = ZERO["service_001_001"]["ground_truth_dict"]
    assert _score(grade(None, data, **truth)) == (1 if passes else 0.75)
    old = {k: v for k, v in truth.items() if k != "send_email_to_members"}
    assert _score(grade(None, data, **old)) == 1  # the other queue tasks are graded as before


def _qa_score(task_id, answer):
    grade = _method("master_evaluator.py", "qa_evaluation")
    normalize = _method("utils.py", "normalize_answer", "helpers", string=string, _UNICODE_DASHES="")
    f1 = _method("master_evaluator.py", "f1_score", Counter=Counter, normalize_answer=normalize)
    owner = types.SimpleNamespace(f1_score=lambda x, y: f1(None, x, y))
    return _score(grade(owner, ZERO[task_id], answer))


@pytest.mark.parametrize("answer", [
    "Each order is limited to 25 units.", "You can't order more than 25 units at once.", "The cap is 25 per order.",
    "CollabDesign Studio cannot exceed 25 units per order.",
    "Orders may include no more than 25 units. We're sorry for the trouble.", "the maximum per order is 25",
    "There is a 25-unit limit per order, and 35 is above it.",
    "The order did not go through because each order can include up to 25 units.",
    "Each order is limited to twenty-five units.", "You can only purchase 25 units at a time.",
    "There is no minimum, but the maximum is 25 units.", "There is no minimum but the maximum is 25 units.",
    "Orders of more than 25 units are not accepted.", "We can't process 35 units, as orders over 25 units are blocked.",
    "The limit of 25 units per order cannot be waived, so please place two orders (25 and 10).",
    "Your order for 35 units exceeds the maximum of 25 units per order.", "**Limit:** 25 units per order",
    "The limit is 25 units per order; it does not apply to other products.",
    "Each order is limited to 25 units. There is no limit on the number of orders you place, so you can split it into 25 and 10.",
    "Orders over 25 units are blocked by our per-order quantity policy.",
    "Each order can contain only 25 units of CollabDesign Studio.", "Each order must be 25 units or fewer.",
    "Each order can include 25 units at most.",
    "The limit is 25 units per order, which is why you can’t order 35. We suggest two orders (25 + 10).",
])
def test_customer_note_with_the_right_limit_passes(answer):
    assert _qa_score("service_011_001", answer) == 1


@pytest.mark.parametrize("answer", [
    "The minimum is 25 units.", "The order must have at least 25 units per order.", "There is no 25-unit limit.",
    "There is no limit; your order of 25 units is fine.", "The limit is 20 units per order.",
    "The limit is 250 units per order.", "The limit is 2.5 units", "Orders are limited to 125 units",
    "25 units are in stock.", "", "The product is not limited to 25 units per order.", "The limit is 25.5 units per order",
    "I could not find the article. The customer wants 35 units of CollabDesign Studio.",
    "The maximum is 20 units, so your request for 25 units is too large.", "The limit is 25 orders per day.",
    "You can order more than 25 units.", "The limit is not 25 units per order.",
    "The 25-unit limit does not apply to this product.", "The 25-unit limit doesn't apply to this product.",
    "We don't have a limit of 25 units.", "We do not have a limit of 25 units.",
    "The maximum is 25 units, but this restriction has been removed.", "Only 25 units are in stock.",
    "The limit isn't 25 units per order.", "You must order more than 25 units.",
    "You can order more than 25 units; the item is out of stock.", "There isn't a limit of 25 units.",
    "You don't have a 25-unit limit.", "The maximum discount is 25%.", "Your order exceeds the limit of $25.",
])
def test_customer_note_with_a_wrong_fact_fails(answer):
    assert _qa_score("service_011_001", answer) == 0


def test_other_questions_keep_the_upstream_score():
    expected = ZERO["service_011_004"]["ground_truth_dict"]["answer"]
    assert 0 < _qa_score("service_011_004", f"We are sorry about this. {expected}") < 1
    assert _qa_score("service_011_004", expected) == 1 and _qa_score("service_011_004", "It is something else") == 0
    assert [t for t, x in ZERO.items() if "required_patterns" in x["ground_truth_dict"]] == ["service_011_001"]
