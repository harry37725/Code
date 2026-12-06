import json
from types import SimpleNamespace

from app.generator import _load_template_files, _readme
from app.graph import build_graph


class FakeModel:
    def __init__(self, patched_backend):
        self.patched_backend = patched_backend

    def invoke(self, prompt):
        if prompt.startswith("Convert this application request"):
            return SimpleNamespace(content=json.dumps({
                "project_name": "Simple List",
                "functional_requirements": ["Create, list, complete, and delete items"],
                "non_functional_requirements": [],
                "acceptance_criteria": [],
                "clarifications": [],
            }))
        files = _load_template_files("generic", "Simple List", "Build a simple list application")
        files["backend/main.py"] = files["backend/main.py"].replace(
            'item["done"] = not item["done"]',
            'item["done"] = False',
        )
        files["README.md"] = _readme("Simple List", "Build a simple list application")
        return SimpleNamespace(content=json.dumps({"files": files}))

    def with_structured_output(self, schema):
        model = self

        class StructuredModel:
            def invoke(self, prompt):
                return {
                    "patches": [{
                        "path": "backend/main.py",
                        "content": model.patched_backend,
                        "explanation": "Toggle the item state instead of always setting it to false.",
                    }]
                }

        return StructuredModel()


def test_failed_generated_tests_are_patched_and_retested(monkeypatch, tmp_path):
    from app import workspace
    import app.graph as graph_module

    monkeypatch.setattr(workspace, "WORKSPACE_ROOT", tmp_path)
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)

    files = _load_template_files("generic", "Simple List", "Build a simple list application")
    broken = files["backend/main.py"].replace(
        'item["done"] = not item["done"]',
        'item["done"] = False',
    )
    fixed = files["backend/main.py"]
    model = FakeModel(fixed)
    monkeypatch.setattr(graph_module, "get_chat_model", lambda: model)

    result = build_graph().invoke({
        "project_id": "debug-loop",
        "user_request": "Build a simple list application",
        "developer_results": [],
        "debug_results": [],
        "updates": [],
        "errors": [],
        "retry_count": 0,
    })

    assert result["test_results"]["passed"] is True
    assert result["retry_count"] == 1
    assert result["debug_results"][0]["status"] == "patched"
    assert result["debug_results"][0]["files_changed"] == ["backend/main.py"]
    assert (tmp_path / "debug-loop/backend/main.py").read_text() == fixed
    assert any(update["agent"] == "debugger" for update in result["updates"])
