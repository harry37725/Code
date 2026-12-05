import pytest

from app.generator import generate_project_files, validate_generated_files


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


def test_generated_paths_cannot_escape_the_project():
    with pytest.raises(ValueError, match="Unsafe generated file path"):
        validate_generated_files({"../outside.py": "print('no')"})
