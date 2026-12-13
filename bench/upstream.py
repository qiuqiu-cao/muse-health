"""Isolated MIT-licensed helpers. Source revisions and notices in THIRD_PARTY.md."""

import re
from typing import NamedTuple


class RubricItem(NamedTuple):
    points: float


# Microsoft SDBench, sdbench/agents/baseline.py @ 304ce9625a046cea97d64e3b1ba5d19217b5095c
def extract_test_list_from_response(response_content: str) -> list[str]:
    """Extract a list of test names and questions from the agent's response.
    Looks for <test>test_name</test> and <question>question_text</question> tags.
    """
    # Single pattern to match both test and question tags in order
    pattern = r"<(test|question)>(.*?)</\1>"

    matches = re.findall(pattern, response_content, re.IGNORECASE | re.MULTILINE | re.DOTALL)

    # Process matches in the order they appear
    all_items = []

    for tag_type, content in matches:
        item = content.strip()
        if item:  # Only check if item exists, no length limit
            if tag_type.lower() == "test":
                all_items.append("Test to order: " + item)
            elif tag_type.lower() == "question":
                all_items.append("Question for the patient: " + item)

    return all_items


def extract_diagnosis_from_response(response_content: str) -> str | None:
    """Extract diagnosis from <diagnosis>...</diagnosis> tags."""
    pattern = r"<diagnosis>(.*?)</diagnosis>"
    match = re.search(pattern, response_content, re.IGNORECASE | re.DOTALL)
    return match.group(1).strip() if match else None


# OpenAI simple-evals, healthbench_eval.py @ 652c89d0ca9df547706735883097e9537d40dc47
def calculate_score(
    rubric_items: list[RubricItem], grading_response_list: list[dict]
) -> float | None:
    total_possible_points = sum(
        rubric_item.points for rubric_item in rubric_items if rubric_item.points > 0
    )
    if total_possible_points == 0:
        # should not happen for overall score, but may happen for tags
        return None

    achieved_points = sum(
        rubric_item.points
        for rubric_item, grading_response in zip(
            rubric_items, grading_response_list, strict=True
        )
        if grading_response["criteria_met"]
    )
    overall_score = achieved_points / total_possible_points
    return overall_score
