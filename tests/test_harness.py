import json

from benchmark.loader import load_jsonl
from harness.demo_agent import DeterministicDemoAgent
from harness.execution import AgentMetadata, AgentResult, ToolCall
from harness.runner import run_case, run_dataset
from app.storage.sqlite_store import RunStore
from harness.replay import replay


def test_demo_agent_passes_cases_and_writes_replayable_jsonl(tmp_path):
    cases = load_jsonl("datasets/enterprise/v1.jsonl")
    output = tmp_path / "run.jsonl"
    rows = run_dataset(DeterministicDemoAgent(), cases, output)
    assert len(rows) == len(cases)
    assert all(row["scores"]["task_success"] for row in rows)
    saved = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert saved[0]["task_id"] == cases[0].id
    assert saved[0]["trace_id"]


def test_wrong_final_state_is_task_failure():
    case = load_jsonl("datasets/enterprise/v1.jsonl")[0]

    class WrongAgent:
        name, version = "wrong", "0"
        def run(self, turns, case):
            return AgentResult("；".join(case.required_facts), {},
                               [ToolCall(c.name, c.arguments) for c in case.expected_tools])

    row = run_case(WrongAgent(), case)
    assert row["scores"]["task_success"] is False
    assert row["scores"]["state_match"] is False


def test_execution_success_is_not_selection_accuracy():
    case = load_jsonl("datasets/enterprise/v1.jsonl")[0]

    class FailedToolAgent:
        name, version = "failed-tool", "0"
        def run(self, turns, case):
            calls = [ToolCall(c.name, c.arguments, success=False) for c in case.expected_tools]
            return AgentResult("；".join(case.required_facts), dict(case.expected_state), calls)

    scores = run_case(FailedToolAgent(), case)["scores"]
    assert scores["tool_selection_and_arguments_match"] is True
    assert scores["tool_execution_success_rate"] == 0


def test_sqlite_store_human_annotation_and_replay(tmp_path):
    case = load_jsonl("datasets/enterprise/v1.jsonl")[0]
    store = RunStore(tmp_path / "runs.sqlite")
    rows = run_dataset(DeterministicDemoAgent(), [case], tmp_path / "run.jsonl", store=store)
    saved = store.get(rows[0]["trace_id"])
    assert saved["task_id"] == case.id
    assert replay(saved["trace_id"], case, store)["scores"]["task_success"] is True
    store.annotate_failure(saved["trace_id"], "other")
    assert store.get(saved["trace_id"])["human_failure_taxonomy"] == "other"


def test_general_adapter_contract_records_shared_run_and_step_trace(tmp_path):
    case = load_jsonl("datasets/enterprise/v1.jsonl")[0]

    class GenericAgent:
        metadata = AgentMetadata(
            agent_id="local-python-agent", name="Local Python Agent",
            framework="python", model="fixture-model", version="dev",
            available_tools=("lookup",), configuration={"temperature": 0},
        )

        def run(self, task, context):
            assert task == "\n".join(case.turns)
            assert context["case_id"] in {case.id, "copy"}
            return AgentResult(
                answer="；".join(case.required_facts),
                final_state=dict(case.expected_state),
                tool_calls=[ToolCall(c.name, c.arguments, {"ok": True}) for c in case.expected_tools],
            )

    from harness.runner import run_dataset
    rows = run_dataset(GenericAgent(), [case, case.model_copy(update={"id": "copy"})],
                       tmp_path / "generic.jsonl")
    assert rows[0]["run_id"] == rows[1]["run_id"]
    assert rows[0]["agent_id"] == "local-python-agent"
    assert rows[0]["framework"] == "python"
    assert rows[0]["execution_steps"][0]["tool_name"] == case.expected_tools[0].name
    assert all(row["scores"]["task_success"] for row in rows)


def test_execution_exception_keeps_its_taxonomy_on_replay(tmp_path):
    case = load_jsonl("datasets/enterprise/v1.jsonl")[0]

    class BrokenAgent(DeterministicDemoAgent):
        def run(self, turns, case):
            raise RuntimeError("adapter failed")

    store = RunStore(tmp_path / "runs.sqlite")
    row, = run_dataset(BrokenAgent(), [case], tmp_path / "run.jsonl", store=store)
    assert row["scores"]["failure_taxonomy"] == "execution"
    assert row["replay"]["scores"]["failure_taxonomy"] == "execution"
    assert row["replay_consistent"] is True


def test_reported_timeout_cannot_pass_with_a_correct_answer(tmp_path):
    case = load_jsonl("datasets/enterprise/v1.jsonl")[0]

    class TimedOutAgent(DeterministicDemoAgent):
        def run(self, turns, case):
            result = super().run(turns, case)
            result.execution_status = "timeout"
            return result

    store = RunStore(tmp_path / "runs.sqlite")
    row, = run_dataset(TimedOutAgent(), [case], tmp_path / "run.jsonl", store=store)
    assert row["scores"]["state_match"] is True
    assert row["scores"]["task_success"] is False
    assert row["scores"]["task_success_verified"] is False
    assert row["scores"]["failure_taxonomy"] == "execution"
    assert row["replay_consistent"] is True
