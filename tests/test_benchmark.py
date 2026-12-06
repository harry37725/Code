from types import SimpleNamespace
import json

from benchmark.run_benchmark import UsageCollector, load_tasks, run_baseline
from app.generator import _load_template_files, _readme


def test_benchmark_has_ten_increasing_prompts_and_ambiguous_case():
    tasks = load_tasks()

    assert len(tasks) == 10
    assert "ambiguous" in tasks[8]["id"]
    assert "share" in tasks[8]["prompt"].lower()


def test_usage_collector_reads_token_and_cost_metadata():
    collector = UsageCollector()
    collector.on_llm_end(SimpleNamespace(
        llm_output={
            "token_usage": {"prompt_tokens": 12, "completion_tokens": 7},
            "total_cost": 0.0012,
        },
        generations=[],
    ))

    assert collector.values() == {
        "input_tokens": 12,
        "output_tokens": 7,
        "cost": 0.0012,
    }


def test_single_call_baseline_uses_one_model_call_and_shared_test_runner(monkeypatch, tmp_path):
    from app import workspace
    import benchmark.run_benchmark as benchmark

    monkeypatch.setattr(workspace, "WORKSPACE_ROOT", tmp_path)
    task = {
        "id": "test-baseline",
        "difficulty": "unit",
        "prompt": "Build a simple task list",
    }
    files = _load_template_files("generic", "Task List", task["prompt"])
    files["README.md"] = _readme("Task List", task["prompt"])

    class OneCallModel:
        def __init__(self):
            self.calls = 0

        def invoke(self, _prompt, config=None):
            self.calls += 1
            return SimpleNamespace(content=json.dumps({"files": files}))

    model = OneCallModel()
    monkeypatch.setattr(benchmark, "get_chat_model", lambda: model)
    monkeypatch.setattr(benchmark, "run_tests", lambda _workspace: {
        "passed": True, "runner": "docker", "output": "passed",
    })

    result = run_baseline(task, tmp_path)

    assert model.calls == 1
    assert result["completed"] is True
    assert result["test_runner"] == "docker"
