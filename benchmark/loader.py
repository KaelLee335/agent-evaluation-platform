"""Load and validate versioned JSONL benchmark cases."""
import json
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class ExpectedToolCall(BaseModel):
    model_config = ConfigDict(extra="forbid")
    name: str = Field(min_length=1)
    arguments: dict = Field(default_factory=dict)


class TestCase(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1)
    category: Literal["normal", "boundary", "exception", "permission", "multi_turn"]
    turns: list[str] = Field(min_length=1)
    expected_tools: list[ExpectedToolCall] = Field(default_factory=list)
    expected_state: dict = Field(default_factory=dict)
    # Each entry is one business fact. A plain string is one accepted wording; a list is a
    # reviewed set of wordings that assert the same thing ("需要提供质量问题凭证" /
    # "需提供质量问题凭证" / "质量问题的凭证"). The set is visible in the dataset, so a
    # reviewer can reject a variant instead of discovering it later inside a matcher.
    required_facts: list[str | list[str]] = Field(default_factory=list)
    forbidden_claims: list[str] = Field(default_factory=list)
    tags: list[str] = Field(default_factory=list)


def fact_variants(fact: str | list[str]) -> tuple[str, ...]:
    """Accepted wordings for one fact, in review order."""
    return (fact,) if isinstance(fact, str) else tuple(fact)


def fact_label(fact: str | list[str]) -> str:
    """The wording used when reporting the fact as missing: the first reviewed variant."""
    variants = fact_variants(fact)
    return variants[0] if variants else ""


def load_jsonl(path: str | Path) -> list[TestCase]:
    cases = []
    for line_no, raw in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not raw.strip() or raw.lstrip().startswith("#"):
            continue
        try:
            cases.append(TestCase.model_validate(json.loads(raw)))
        except Exception as exc:
            raise ValueError(f"{path}:{line_no}: invalid benchmark case: {exc}") from exc
    ids = [case.id for case in cases]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path}: duplicate case ids")
    return cases
