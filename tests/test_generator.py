import pytest

from app.generator import (
    _load_template_files,
    _readme,
    generate_project_files,
    infer_project_name,
    validate_generated_files,
)


@pytest.mark.parametrize(
    ("prompt", "expected"),
    [
        ("Build a todo app with create, complete and delete", "Todo App"),
        ("Build a calculator API with arithmetic endpoints", "Calculator API"),
        ("Create an expense tracker", "Expense Tracker"),
        ("Make a photo gallery with albums", "Photo Gallery"),
        ("I want to build a recipe planner for families", "Recipe Planner"),
        ("Please create a team project tracker that supports sharing", "Team Project Tracker"),
        ("Develop a chatbot using a hosted language model", "Chatbot"),
        ("Generate an AI study planner", "AI Study Planner"),
        ("Write a URL shortener with custom links", "URL Shortener"),
        ("Build", "Generated Application"),
    ],
)
def test_infer_project_name_from_prompt(prompt, expected):
    assert infer_project_name(prompt) == expected


def test_template_personalizes_title_package_and_generic_task_state():
    files = _load_template_files(
        "generic",
        "Todo App",
        "Build a todo app with create, complete and delete",
    )

    assert '"name": "todo-app"' in files["frontend/package.json"]
    assert "<h1>Todo App</h1>" in files["frontend/src/App.jsx"]
    assert "A clear place for everything you want to get done." in files["frontend/src/App.jsx"]
    assert "Build a todo app" not in files["frontend/src/App.jsx"]
    assert "items left" in files["frontend/src/App.jsx"]
    assert 'className={item.done ? "completed" : ""}' in files["frontend/src/App.jsx"]
    assert 'item.done ? "check done" : "check"' in files["frontend/src/App.jsx"]
    assert "Your list is empty" in files["frontend/src/App.jsx"]


def test_all_templates_use_non_conflicting_ports_and_project_root_run_commands():
    for kind in ("generic", "shopping"):
        files = _load_template_files(kind, "Example App", "Build an example app")
        vite_config = files["frontend/vite.config.js"]
        assert "port: 5174" in vite_config
        assert "strictPort: true" in vite_config
        assert "http://127.0.0.1:8001" in vite_config

    readme = _readme("Example App", "Build an example app")
    assert "from the generated project root" in readme
    assert "uvicorn main:app --app-dir backend --reload --port 8001" in readme
    assert "npm --prefix frontend run dev" in readme
    assert "http://localhost:5174" in readme


def test_shopping_request_builds_frontend_backend_and_real_shop_features():
    files, mode, warning = generate_project_files(
        "Build a shopping app with product search and checkout",
        "Shopping App",
    )

    assert mode == "shopping_template"
    assert warning is None
    assert "frontend/src/App.jsx" in files
    assert "ShoppingBag" in files["frontend/src/App.jsx"]
    assert "checkout" in files["frontend/src/App.jsx"].lower()
    assert "/api/orders" in files["backend/main.py"]
    assert "test_checkout_calculates_order_total" in files["backend/test_main.py"]
    assert files[".gitignore"]
    assert "port: 5174" in files["frontend/vite.config.js"]
    assert "http://127.0.0.1:8001" in files["frontend/vite.config.js"]
    assert "--port 8001" in files["README.md"]
    assert "http://localhost:5174" in files["README.md"]


def test_generated_paths_cannot_escape_the_project():
    with pytest.raises(ValueError, match="Unsafe generated file path"):
        validate_generated_files({"../outside.py": "print('no')"})


def test_generated_dotfiles_only_allow_the_root_gitignore():
    with pytest.raises(ValueError, match="Disallowed generated file path"):
        validate_generated_files({".env": "secret"})

    files, _, _ = generate_project_files("Build a task list", "Task List")
    assert ".gitignore" in files
