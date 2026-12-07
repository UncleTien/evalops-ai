"""The reviewed pilot fixtures: ground truth is pinned here, independently of the fixture file and of any model output."""

import json
from pathlib import Path

import pytest

from evalops.datasets import Case
from evalops.experiments import PromptAsset, render_prompt
from evalops.llm_gateway import input_upper_bound

FIXTURES = Path(__file__).parent / "fixtures"
EXPECTED = {  # authored by the owner's review sheet, never derived from a run
    "p-qa-1": {"answers": ["Na"]}, "p-qa-2": {"answers": ["366"]}, "p-qa-3": {"answers": ["Canberra"]},
    "p-qa-4": {"answers": ["51"]},
    "p-ext-1": {"value": {"item": "lamps", "qty": 4}, "paths": ["/item", "/qty"]},
    "p-ext-2": {"value": {"city": "Lyon", "year": 1998}, "paths": ["/city", "/year"]},
}
cases = [Case.model_validate(c) for c in json.loads((FIXTURES / "t06_pilot_cases.json").read_text())]
prompt = PromptAsset.model_validate(json.loads((FIXTURES / "t06_pilot_prompt.json").read_text()))


def test_the_six_cases_keep_their_reviewed_ground_truth():
    assert [c.id for c in cases] == list(EXPECTED)
    for case in cases:
        expected = case.expected.model_dump() if hasattr(case.expected, "model_dump") else case.expected
        for key, value in EXPECTED[case.id].items():
            assert expected[key] == value


def test_extraction_input_carries_the_copy_instruction_and_qa_prompt_forbids_decoration():
    by_id = {c.id: c for c in cases}
    assert "Copy the item word exactly as written in the source text." in by_id["p-ext-1"].input
    for phrase in ("short answer", "No explanation", "no Markdown", "no added punctuation"):
        assert phrase in prompt.system
    assert prompt.template == "{input}" and prompt.version == "1"


@pytest.mark.parametrize("case", cases, ids=lambda c: c.id)
def test_every_rendered_request_is_under_the_local_input_limit(case):
    assert input_upper_bound(prompt.system, render_prompt(prompt.template, case)) <= 320
