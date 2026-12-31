"""Expected answers must agree with the task instructions."""
import json
from pathlib import Path

import pytest

DATA = Path(__file__).parents[1] / "data"
FILES = ["test_zero_shot.json", "test_demo_aug.json"]
CORRECTED = {
    "admin_033_004": ("expiration", "NinetyDays"),  # every 90 days
    "sales_012_003": ("expected_revenue", 4 * 9000 + 1500),
    "sales_015_005": ("answer", "UnitySim Essentials"),
}


def tasks(name):
    return {task["task_id"]: task for task in json.loads((DATA / name).read_text())}


@pytest.mark.parametrize("name", FILES)
def test_sorted_value_sets_expect_sorted_values(name):
    for i in range(1, 6):
        task = tasks(name)[f"admin_032_00{i}"]
        requested, expected = (task[key]["comma_separated_values"].split(", ") for key in ("instance_dict", "ground_truth_dict"))
        assert expected == sorted(requested)


@pytest.mark.parametrize("name", FILES)
def test_corrected_answers(name):
    answers = {task_id: task["ground_truth_dict"] for task_id, task in tasks(name).items()}
    for task, (key, value) in CORRECTED.items():
        assert answers[task][key] == value
    assert answers["service_007_005"]["milestones"][0]["milestoneName"] == "Escalate case"
