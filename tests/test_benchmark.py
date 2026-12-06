from types import SimpleNamespace
import json
import sys

import pytest

from benchmark.run_benchmark import (
    UsageCollector,
    _render_markdown,
    docker_available,
    load_tasks,
    main,
    run_baseline,
)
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


def test_baseline_requires_llm_unless_template_mode_is_explicit(monkeypatch, tmp_path, capsys):
    import benchmark.run_benchmark as benchmark

    monkeypatch.setattr(benchmark, "get_chat_model", lambda: None)
    monkeypatch.setattr(
        sys,
        "argv",
        ["run_benchmark", "--baseline", "--output-dir", str(tmp_path)],
    )

    with pytest.raises(SystemExit) as exc_info:
        main()

    assert exc_info.value.code == 2
    assert "No LLM is configured" in capsys.readouterr().err
    assert not (tmp_path / "results.json").exists()


def test_benchmark_summary_reports_approach_counts_averages_and_template_labels():
    markdown = _render_markdown({
        "generated_at": "test timestamp",
        "llm_configured": False,
        "provider": "OpenAI",
        "model": "gpt-test",
        "docker_available": False,
        "multi_agent": [
            {
                "task_id": "one",
                "completed": True,
                "tests_passed": True,
                "debug_iterations": 1,
                "wall_time_s": 1.0,
                "input_tokens": 10,
                "output_tokens": 5,
                "cost": None,
                "generation_mode": "template",
            },
            {
                "task_id": "two",
                "completed": False,
                "tests_passed": False,
                "debug_iterations": 0,
                "wall_time_s": 3.0,
                "input_tokens": None,
                "output_tokens": None,
                "cost": None,
                "generation_mode": "template",
            },
        ],
        "baseline": None,
    })

    assert "LLM configured: `False`" in markdown
    assert "Docker available: `False`" in markdown
    assert "| multi agent | 1/2 | 1/2 | 0.50 | 2.00 | 10.00 | 5.00 |" in markdown
    assert "multi agent (template)" in markdown


def test_docker_availability_metadata_is_false_without_docker(monkeypatch):
    import benchmark.run_benchmark as benchmark

    monkeypatch.setattr(benchmark.shutil, "which", lambda _name: None)

    assert docker_available() is False
