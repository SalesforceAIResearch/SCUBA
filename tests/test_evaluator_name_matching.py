"""Sales process and list view evaluation, on metadata as the sf CLI writes it."""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from scuba.phases.evaluation import milestone_evaluator_admin, milestone_evaluator_sales


def test_sales_process_file_keeps_the_spaces_of_its_name():
    workflows = json.loads((Path(milestone_evaluator_sales.__file__).parent / "evaluation_data_retrieval_workflows_sales.json").read_text())
    assert workflows["create_sales_process"][0]["params"]["filepath"] == "businessProcesses/{sales_process_name}.businessProcess-meta.xml"


@pytest.mark.parametrize("stages,expected", [
    (["Needs Analysis", "Proposal%2FPrice Quote", "Closed Won"], [True, True, True]),
    (["Needs Analysis", "Proposal%2FPrice Quote", "Closed Won", "Closed Lost"], [True, True, False]),
    (["Needs Analysis", "Closed Won"], [True, False, False]),
])
def test_sales_process_stages_are_compared_decoded(stages, expected):
    data = {"sales_process_metadata": [SimpleNamespace(metadata={"BusinessProcess": {"values": [{"fullName": s} for s in stages]}})]}
    milestones = milestone_evaluator_sales.MilestoneEvaluator.evaluate_template_create_sales_process(
        None, data, sales_process_name="B2C", comma_separated_stages_list="Needs Analysis, Proposal%2FPrice Quote, Closed Won")
    assert [m["is_success"] for m in milestones] == expected


@pytest.mark.parametrize("object_name,key,field", [
    ("Account", "ACCOUNT.TYPE", "ACCOUNT.TYPE"),
    ("Contact", "TITLE", "CONTACT.TITLE"),
    ("Case", "CASES.STATUS", "CASES.STATUS"),
])
@pytest.mark.parametrize("value,expected", [("Prospect", True), ("Partner", False)])
def test_list_view_filter_fields_match_with_or_without_the_object(object_name, key, field, value, expected):
    data = {
        "list_view_info": SimpleNamespace(records=[{"SobjectType": object_name}]),
        "list_view_metadata": [SimpleNamespace(metadata={"ListView": {"filters": {"field": field, "operation": "equals", "value": value}}})],
    }
    milestones = milestone_evaluator_admin.MilestoneEvaluator.evaluate_template_create_list_view(
        None, data, object_name=object_name, list_name="View", key1=key, operator1="equals", value1="Prospect",
        key2="OTHER", operator2="equals", value2="x")
    assert [m["is_success"] for m in milestones] == [True, True, expected, False]
