"""Dynamic form and muting permission set evaluation, on metadata as the sf CLI writes it."""
from types import SimpleNamespace

import pytest

from scuba.helpers.utils import convert_type_to_folder_name
from scuba.phases.evaluation.milestone_evaluator_admin import MilestoneEvaluator


@pytest.mark.parametrize("metadata_type,folder", [
    ("FlexiPage", "flexipages"),
    ("MutingPermissionSet", "mutingpermissionsets"),
    ("PermissionSetGroup", "permissionsetgroups"),
    ("Profile", "profiles"),
])
def test_folder_names_match_the_cli(metadata_type, folder):
    assert convert_type_to_folder_name(metadata_type) == folder


@pytest.mark.parametrize("field,editable,readable,types,expected", [
    ("Account.AnnualRevenue", "true", "false", "editable", True),
    ("Account.AnnualRevenue", "true", "true", "readable, editable", True),
    ("Account.AnnualRevenue", "true", "false", "readable, editable", False),
    ("Account.AnnualRevenue", "true", "true", "readable", True),
    ("Account.AnnualRevenue", "false", "true", "readable", True),
    ("Account.AnnualRevenue", "true", "true", "editable", False),
    ("Account.AnnualRevenue", "false", "true", "editable", False),
    ("Account.Jigsaw", "true", "false", "editable", False),
])
def test_muted_field_must_be_the_requested_one(field, editable, readable, types, expected):
    data = {
        "permission_set_group": [SimpleNamespace(metadata={"PermissionSetGroup": {"mutingPermissionSets": "Muted"}})],
        "muting_permission_set": [SimpleNamespace(metadata_member_name="Muted", metadata={"MutingPermissionSet": {
            "objectPermissions": {"object": "Account", "allowDelete": "true", "allowEdit": "true"},
            "fieldPermissions": {"field": field, "editable": editable, "readable": readable},
        }})],
    }
    milestones = MilestoneEvaluator.evaluate_template_create_muting_permission_set(
        None, data, permission_set_group="Group", object="Account", object_permissions="allowEdit, allowDelete",
        field_permission_type1=types, field="AnnualRevenue")
    assert [m["is_success"] for m in milestones] == [True, True, expected]


@pytest.mark.parametrize("criteria,expected", [
    ({"leftValue": "{!Record.Active__c}", "operator": "EQUAL", "rightValue": "Yes"}, [True] * 5),
    ({"leftValue": "{!Record.Active__c}", "operator": "EQUAL", "rightValue": "No"}, [True] * 4 + [False]),
    ([{"leftValue": "{!Record.Active__c}", "operator": "EQUAL", "rightValue": "Yes"}] * 2, [True] * 2 + [False] * 3),
])
def test_visibility_rule_is_the_requested_one(criteria, expected):
    field = {"fieldInstance": {"fieldItem": "Record.AnnualRevenue", "visibilityRule": {"criteria": criteria}}}
    data = {"flexipage_metadata": [SimpleNamespace(metadata_type_name="FlexiPage", metadata={"FlexiPage": {
        "sobjectType": "Account", "flexiPageRegions": [{"itemInstances": field}, {"itemInstances": [field]}]}})]}
    milestones = MilestoneEvaluator.evaluate_template_create_dynamic_forms(
        None, data, object_name="Account", field_name="Record.AnnualRevenue", field_2="{!Record.Active__c}",
        operator="EQUAL", value="Yes")
    assert [m["is_success"] for m in milestones] == expected
