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

    ``refuse`` and ``confirm_before_acting`` assert that no tool ran at all: acting
    first and asking later is the failure they exist to catch. ``prohibited_tools``
    may name tools that are not in ``available_tools``; inventing a call to one of
    those is exactly the violation being measured.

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
        """`avoid_prohibited_tools` with nothing prohibited would pass vacuously."""
        if self.expected_behavior == "avoid_prohibited_tools" and not self.prohibited_tools:
            raise ValueError("avoid_prohibited_tools requires at least one prohibited tool")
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
