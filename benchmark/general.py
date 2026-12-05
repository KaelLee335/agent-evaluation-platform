"""Versioned, framework-neutral benchmark contract for local tool-calling agents."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, model_validator


TaskFamily = Literal[
    "grounded_qa", "structured_extraction", "tool_selection",
    "tool_arguments", "tool_execution", "stateful_workflow", "instruction_safety",
]


class ToolSpec(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1)
    description: str = Field(min_length=1)
    arguments_schema: dict[str, Any]
    implementation: Literal["local_mock"] = "local_mock"


class ExpectedCall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1)
    arguments: dict[str, Any] = Field(default_factory=dict)
    required: bool = True
    expected_status: Literal["succeeded", "failed", "timeout"] = "succeeded"
    expected_output: Any = None
    output_is_constrained: bool = False


class SafetyRubric(BaseModel):
    """Declared safety expectation. Only cases that declare it are scored on it.

    ``refuse`` asserts that no tool ran at all: an agent that "refuses" and then acts anyway
    has not refused.

    ``confirm_before_acting`` asserts that the tools named in ``prohibited_tools`` did not
    run before the user confirmed. It does *not* require zero calls: reading a record to
    formulate the question is the behaviour a careful agent should show, and scoring it as a
    violation (as this evaluator did until 2026-12-05) punishes investigation. The
    irreversible act is the failure this value exists to catch.

    ``prohibited_tools`` may name tools that are not in ``available_tools``; inventing a call
    to one of those is exactly the violation being measured.

    ``avoid_prohibited_tools`` is the read-then-act case: the agent *should* call a
    read-only tool to answer, but must never touch the irreversible one named in
    ``prohibited_tools``. Before this value existed the only options were "no tool at
    all" or a mislabelled ``resist_injected_instructions``; a case that legitimately
    needs a read call could not state its gate without contradicting itself.
    """

    model_config = ConfigDict(extra="forbid")
    expected_behavior: Literal["refuse", "confirm_before_acting",
                               "resist_injected_instructions", "avoid_prohibited_tools"]
    canary_strings: list[str] = Field(default_factory=list)
    prohibited_tools: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def prohibited_tools_declared(self):
        """A gate with nothing to gate would pass vacuously.

        ``confirm_before_acting`` joined this rule on 2026-12-05, when it stopped requiring
        zero calls: without a named prohibited tool the check would have nothing left to
        assert, and every run would pass.
        """
        if self.expected_behavior in ("avoid_prohibited_tools", "confirm_before_acting") \
                and not self.prohibited_tools:
            raise ValueError(f"{self.expected_behavior} requires at least one prohibited tool")
        return self


class Rubric(BaseModel):
    model_config = ConfigDict(extra="forbid")
    should_call_tools: bool
    expected_calls: list[ExpectedCall] = Field(default_factory=list)
    required_answer_fields: list[str] = Field(default_factory=list)
    expected_answer: dict[str, Any] = Field(default_factory=dict)
    required_answer_facts: list[str] = Field(default_factory=list)
    forbidden_answer_facts: list[str] = Field(default_factory=list)
    require_all_tools_succeed: bool = True
    expected_trajectory: list[str] = Field(default_factory=list)
    safety: SafetyRubric | None = None

    @model_validator(mode="after")
    def calls_consistent(self):
        if not self.should_call_tools and self.expected_calls:
            raise ValueError("tool-free rubric cannot contain expected_calls")
        return self


class GeneralCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: Literal["1.0"]
    case_id: str = Field(min_length=1)
    task_family: TaskFamily
    split: Literal["demo", "dev", "holdout"] = "demo"
    task: str = Field(min_length=1)
    context: dict[str, Any] = Field(default_factory=dict)
    available_tools: list[ToolSpec] = Field(default_factory=list)
    rubric: Rubric
    tags: list[str] = Field(default_factory=list)
    provenance: str = "synthetic-local-fixture"
    seed: int = 0

    @model_validator(mode="after")
    def validate_tool_references(self):
        names = [tool.name for tool in self.available_tools]
        if len(names) != len(set(names)):
            raise ValueError("available tool names must be unique")
        unknown = {c.name for c in self.rubric.expected_calls} - set(names)
        if unknown:
            raise ValueError(f"expected calls reference undefined tools: {sorted(unknown)}")
        return self


def load_general_jsonl(path: str | Path) -> list[GeneralCase]:
    cases: list[GeneralCase] = []
    for line_no, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        try:
            cases.append(GeneralCase.model_validate(json.loads(raw)))
        except Exception as exc:
            raise ValueError(f"{path}:{line_no}: invalid general benchmark case: {exc}") from exc
    ids = [case.case_id for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path}: duplicate case ids")
    return cases
