import argparse
import json
import os
import site
import tempfile
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

REPO_ROOT = Path(__file__).resolve().parents[1]
ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(REPO_ROOT))
for package_path in site.getsitepackages():
    if package_path not in sys.path:
        sys.path.append(package_path)

from app import workspace
from app.generator import generate_project_files, infer_project_name, validate_generated_files
from app.graph import build_graph
from app.llm import get_chat_model
from app.sandbox import run_tests
from app.workspace import write_project_file
from langchain_core.callbacks import BaseCallbackHandler


class UsageCollector(BaseCallbackHandler):
    def __init__(self):
        self.input_tokens = 0
        self.output_tokens = 0
        self.cost = 0.0
        self.has_tokens = False
        self.has_cost = False

    def on_llm_end(self, response, **kwargs):
        output = response.llm_output or {}
        usage = output.get("token_usage") or output.get("usage") or {}
        if usage:
            self.input_tokens += int(usage.get("prompt_tokens", usage.get("input_tokens", 0)))
            self.output_tokens += int(usage.get("completion_tokens", usage.get("output_tokens", 0)))
            self.has_tokens = True
        for key in ("total_cost", "cost", "estimated_cost"):
            if key in output:
                self.cost += float(output[key])
                self.has_cost = True
                break
        if not self.has_tokens:
            for generations in response.generations:
                for generation in generations:
                    metadata = getattr(generation.message, "usage_metadata", None)
                    if metadata:
                        self.input_tokens += int(metadata.get("input_tokens", 0))
                        self.output_tokens += int(metadata.get("output_tokens", 0))
                        self.has_tokens = True

    def values(self) -> dict[str, int | float | None]:
        return {
            "input_tokens": self.input_tokens if self.has_tokens else None,
            "output_tokens": self.output_tokens if self.has_tokens else None,
            "cost": round(self.cost, 8) if self.has_cost else None,
        }


def load_tasks() -> list[dict[str, str]]:
    return json.loads((ROOT / "tasks.json").read_text(encoding="utf-8"))


def run_multi_agent(task: dict[str, str], workspace_root: Path) -> dict[str, Any]:
    project_id = f"bench-{task['id']}-{uuid4().hex[:8]}"
    collector = UsageCollector()
    initial = {
        "project_id": project_id,
        "user_request": task["prompt"],
        "developer_results": [],
        "debug_results": [],
        "updates": [],
        "errors": [],
        "retry_count": 0,
        "approval_status": "pending",
        "current_stage": "requirements",
    }
    started = time.perf_counter()
    result = build_graph().invoke(initial, config={"callbacks": [collector]})
    elapsed = time.perf_counter() - started
    gate = result.get("quality_gate", {})
    return {
        "task_id": task["id"],
        "difficulty": task["difficulty"],
        "completed": bool(gate.get("approved")),
        "tests_passed": bool(result.get("test_results", {}).get("passed")),
        "debug_iterations": result.get("retry_count", 0),
        "wall_time_s": round(elapsed, 3),
        **collector.values(),
        "test_runner": result.get("test_results", {}).get("runner"),
        "failure_reasons": gate.get("reasons", []),
    }


def run_baseline(task: dict[str, str], workspace_root: Path) -> dict[str, Any]:
    project_id = f"baseline-{task['id']}-{uuid4().hex[:8]}"
    collector = UsageCollector()
    started = time.perf_counter()
    model = get_chat_model()
    files, mode, warning = generate_project_files(
        task["prompt"],
        infer_project_name(task["prompt"]),
        model=model,
        callbacks=[collector] if model else None,
    )
    files = validate_generated_files(files)
    for path, content in files.items():
        write_project_file(project_id, path, content)
    tests = run_tests(workspace_root / project_id)
    elapsed = time.perf_counter() - started
    return {
        "task_id": task["id"],
        "difficulty": task["difficulty"],
        "completed": bool(tests.get("passed")),
        "tests_passed": bool(tests.get("passed")),
        "debug_iterations": 0,
        "wall_time_s": round(elapsed, 3),
        **collector.values(),
        "generation_mode": mode,
        "test_runner": tests.get("runner"),
        "failure_reasons": [] if tests.get("passed") else [tests.get("output", "Test run failed.")],
        "warning": warning,
    }


def _render_markdown(results: dict[str, Any]) -> str:
    lines = [
        "# Forge benchmark results",
        "",
        f"Generated: {results['generated_at']}",
        "",
        "| Approach | Task | Completed | Tests passed | Debug iterations | Wall time (s) | Input tokens | Output tokens | Cost |",
        "| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for approach in ("multi_agent", "baseline"):
        entries = results.get(approach)
        if entries is None:
            continue
        for entry in entries:
            lines.append(
                "| {approach} | {task} | {completed} | {tests} | {debug} | {time} | {input} | {output} | {cost} |".format(
                    approach=approach.replace("_", " "),
                    task=entry["task_id"],
                    completed=entry["completed"],
                    tests=entry["tests_passed"],
                    debug=entry["debug_iterations"],
                    time=entry["wall_time_s"],
                    input=entry["input_tokens"] if entry["input_tokens"] is not None else "n/a",
                    output=entry["output_tokens"] if entry["output_tokens"] is not None else "n/a",
                    cost=entry["cost"] if entry["cost"] is not None else "n/a",
                )
            )
    lines.append("")
    lines.append("Token and cost values are `n/a` when the selected provider does not expose usage metadata.")
    return "\n".join(lines) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Forge's project-generation benchmark.")
    parser.add_argument(
        "--baseline",
        action="store_true",
        help="Also run a single-call code-generation baseline for every prompt.",
    )
    parser.add_argument("--output-dir", type=Path, default=ROOT)
    args = parser.parse_args()

    os.environ["AUTO_APPROVE"] = "true"
    tasks = load_tasks()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    results: dict[str, Any] = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "llm_configured": get_chat_model() is not None,
        "multi_agent": [],
        "baseline": [] if args.baseline else None,
    }
    with tempfile.TemporaryDirectory(prefix="forge-benchmark-") as directory:
        workspace_root = Path(directory)
        workspace.WORKSPACE_ROOT = workspace_root
        for index, task in enumerate(tasks, start=1):
            print(f"[{index}/{len(tasks)}] Multi-agent: {task['id']}", flush=True)
            results["multi_agent"].append(run_multi_agent(task, workspace_root))
            if args.baseline:
                print(f"[{index}/{len(tasks)}] Baseline: {task['id']}", flush=True)
                results["baseline"].append(run_baseline(task, workspace_root))

    (args.output_dir / "results.json").write_text(
        json.dumps(results, indent=2) + "\n",
        encoding="utf-8",
    )
    (args.output_dir / "results.md").write_text(_render_markdown(results), encoding="utf-8")
    print(f"Results written to {args.output_dir / 'results.json'} and {args.output_dir / 'results.md'}")


if __name__ == "__main__":
    main()
