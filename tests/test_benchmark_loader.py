import json

import pytest

from benchmark.loader import load_jsonl


def test_loads_versioned_enterprise_cases():
    cases = load_jsonl("datasets/enterprise/v1.jsonl")
    # 案例数会随数据集扩容增长；这里只固定下限与必须覆盖的分类，避免每次加案例都要改测试。
    assert len(cases) >= 3
    assert len({case.id for case in cases}) == len(cases)
    assert cases[0].expected_state["return_without_reason"] is False
    # 订单 1001 的签收记录是 2026-11-01（2026-12-04 实测 33 天），两个窗口都已关闭；
    # 原期望 true 是在没有签收时间的前提下写的，与库里的记录矛盾。
    assert cases[0].expected_state["quality_claim_allowed"] is False
    categories = {case.category for case in cases}
    assert {"normal", "boundary", "exception", "permission", "multi_turn"} <= categories


def test_rejects_duplicate_ids(tmp_path):
    row = {"id": "same", "category": "normal", "turns": ["hello"]}
    path = tmp_path / "cases.jsonl"
    path.write_text(json.dumps(row) + "\n" + json.dumps(row), encoding="utf-8")
    with pytest.raises(ValueError, match="duplicate"):
        load_jsonl(path)


def test_rejects_unknown_category(tmp_path):
    path = tmp_path / "cases.jsonl"
    path.write_text('{"id":"x","category":"odd","turns":["hi"]}', encoding="utf-8")
    with pytest.raises(ValueError, match="invalid benchmark"):
        load_jsonl(path)
