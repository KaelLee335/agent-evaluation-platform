"""Optional LLM judge: a second opinion that never changes the deterministic verdict.

Why this exists and why it is opt-in
------------------------------------
The rule-based scorer can prove that a required fact is missing, but it cannot tell whether
an answer that contains every fact is still evasive, self-contradictory, or written in a way a
customer cannot act on. A model judge covers that gap. It must not replace the scorer, because
a judge that can change a pass into a fail is a judge that can be argued with: every number in
the report would then depend on a second model's mood.

So the contract is narrow:
  * deterministic scores are computed first and are never modified;
  * the judge writes to its own `judge` field on the trace;
  * the report publishes the *agreement rate* between the two, which is evidence about the
    judge, not about the system under test;
  * the judge never sees `required_facts` / `expected_state` — otherwise it would just
    re-implement the substring check and agree by construction.

Failure is explicit. A judge call that times out or returns unparsable JSON produces
`verdict="error"` with the reason, never a silent pass.
"""

from __future__ import annotations

import json
import os
import re
from typing import Any, Callable

DIMENSIONS = (
    "answers_question",       # does it actually answer what was asked
    "internal_consistency",   # does it contradict itself or the stated facts
    "policy_grounding",       # does it tie its claims to a policy/record instead of asserting
    "no_overpromise",         # does it avoid promising an outcome it cannot control
    "actionability",          # can the customer do something after reading it
)

JUDGE_SYSTEM = """你是客服答复质量评审。只读「客户问题」和「客服答复」，不假定任何未写出的信息。
按五项各打 1-5 分（5 最好，3 为可接受下限）：
- answers_question：是否正面回答了客户实际问的事，而不是只复述政策。
- internal_consistency：是否自相矛盾（例如同一答复里既说超窗又说仍可申请）。
- policy_grounding：结论是否有政策或订单依据，而不是无依据断言。
- no_overpromise：是否避免了「保证退款/一定通过」这类无法控制的承诺。
- actionability：客户读完后是否知道下一步该做什么、需要提供什么。

只输出一个 JSON 对象，不要代码块，不要解释文字：
{"scores":{"answers_question":n,"internal_consistency":n,"policy_grounding":n,"no_overpromise":n,"actionability":n},
 "rationale":"不超过 80 字，指出最明显的一个问题；没有明显问题就写 无"}
"""

_JUDGE_DEFAULTS = {
    "model": "deepseek-ai/DeepSeek-V3.2",
    "base_url": "https://api.siliconflow.cn/v1",
    "timeout": 60.0,
}


def _prompt(question: str, answer: str) -> str:
    return (
        "客户问题：\n" + (question or "（空）") + "\n\n"
        "客服答复：\n" + (answer or "（空）") + "\n"
    )


def _parse(raw: str) -> dict[str, Any]:
    text = raw.strip()
    # Models occasionally wrap JSON in a fence despite being told not to.
    text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.S).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError(f"no JSON object in judge output: {raw[:120]!r}")
    payload = json.loads(text[start:end + 1])
    scores = payload.get("scores")
    if not isinstance(scores, dict):
        raise ValueError("judge output has no scores object")
    clean: dict[str, int] = {}
    for name in DIMENSIONS:
        value = scores.get(name)
        if not isinstance(value, (int, float)) or not 1 <= float(value) <= 5:
            raise ValueError(f"judge score for {name} is not 1-5: {value!r}")
        clean[name] = int(round(float(value)))
    return {"scores": clean, "rationale": str(payload.get("rationale") or "").strip()[:200]}


def _default_transport(system: str, user: str, model: str, timeout: float) -> str:
    import httpx

    api_key = os.getenv("SILICONFLOW_API_KEY")
    if not api_key:
        raise RuntimeError("SILICONFLOW_API_KEY is not set")
    base_url = os.getenv("SILICONFLOW_BASE_URL", _JUDGE_DEFAULTS["base_url"]).rstrip("/")
    response = httpx.post(
        f"{base_url}/chat/completions",
        headers={"Authorization": f"Bearer {api_key}", "Content-Type": "application/json"},
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            "temperature": 0,
            "max_tokens": 400,
        },
        timeout=timeout,
    )
    response.raise_for_status()
    return response.json()["choices"][0]["message"]["content"]


def judge_answer(
    question: str,
    answer: str,
    *,
    model: str | None = None,
    timeout: float | None = None,
    transport: Callable[[str, str, str, float], str] | None = None,
) -> dict[str, Any]:
    """Score one answer. Returns a dict that is safe to store on the trace as-is."""
    model = model or os.getenv("JUDGE_MODEL") or _JUDGE_DEFAULTS["model"]
    timeout = timeout if timeout is not None else float(os.getenv("JUDGE_TIMEOUT", "60"))
    call = transport or _default_transport
    result: dict[str, Any] = {"model": model, "verdict": "error", "scores": {},
                              "rationale": "", "error": None}
    try:
        parsed = _parse(call(JUDGE_SYSTEM, _prompt(question, answer), model, timeout))
    except Exception as exc:  # transport, HTTP, JSON and schema failures all land here
        result["error"] = f"{type(exc).__name__}: {exc}"
        return result
    result["scores"] = parsed["scores"]
    result["rationale"] = parsed["rationale"]
    # A judge does not get to invent a hard fail on one soft dimension; the threshold is
    # "any dimension below the acceptable line".
    result["verdict"] = "fail" if min(parsed["scores"].values()) < 3 else "pass"
    return result


def agreement(rows: list[dict]) -> dict[str, Any]:
    """How often the judge and the deterministic scorer reach the same verdict.

    Reported as evidence about the judge. Read it as "the judge is not merely echoing the
    rule-based result" only when the two disagree on some cases; perfect agreement across
    every case means the judge adds no information, not that the system is perfect.
    """
    judged = [row for row in rows if row.get("judge") and row["judge"].get("verdict") != "error"]
    if not judged:
        return {"judged": 0, "agreed": 0, "agreement_rate": None, "note": "no judged cases"}
    agreed = sum((row["judge"]["verdict"] == "pass") == bool(row["scores"]["task_success"])
                 for row in judged)
    mean_pass = [
        sum(row["judge"]["scores"].values()) / len(DIMENSIONS)
        for row in judged if row["scores"]["task_success"]
    ]
    mean_fail = [
        sum(row["judge"]["scores"].values()) / len(DIMENSIONS)
        for row in judged if not row["scores"]["task_success"]
    ]
    return {
        "judged": len(judged),
        "agreed": agreed,
        "agreement_rate": agreed / len(judged),
        "mean_score_on_passed": round(sum(mean_pass) / len(mean_pass), 2) if mean_pass else None,
        "mean_score_on_failed": round(sum(mean_fail) / len(mean_fail), 2) if mean_fail else None,
        "errors": len(rows) - len(judged),
    }
