from zipfile import ZipFile

from app import workspace


def test_make_archive_excludes_ignored_build_and_sandbox_directories(monkeypatch, tmp_path):
    monkeypatch.setattr(workspace, "WORKSPACE_ROOT", tmp_path)
    project = tmp_path / "archive-test"
    (project / "backend").mkdir(parents=True)
    (project / "backend/main.py").write_text("app = True")
    (project / ".gitignore").write_text("node_modules/\n")
    (project / "frontend/node_modules/package").parent.mkdir(parents=True)
    (project / "frontend/node_modules/package").write_text("ignored")
    (project / "frontend/dist/bundle.js").parent.mkdir(parents=True)
    (project / "frontend/dist/bundle.js").write_text("ignored")
    (project / "backend/__pycache__/module.pyc").parent.mkdir()
    (project / "backend/__pycache__/module.pyc").write_text("ignored")
    (project / ".venv/lib/package").parent.mkdir(parents=True)
    (project / ".venv/lib/package").write_text("ignored")
    (project / ".pytest_cache/v/cache/nodeids").parent.mkdir(parents=True)
    (project / ".pytest_cache/v/cache/nodeids").write_text("ignored")
    (project / ".forge-test-deps-abc/site.py").parent.mkdir()
    (project / ".forge-test-deps-abc/site.py").write_text("ignored")
    (project / ".DS_Store").write_text("ignored")

    archive = workspace.make_archive("archive-test")

    with ZipFile(archive) as zipped:
        names = set(zipped.namelist())
    assert "backend/main.py" in names
    assert ".gitignore" in names
    assert not any(
        name.startswith((
            "frontend/node_modules/",
            "frontend/dist/",
            "backend/__pycache__/",
            ".venv/",
            ".pytest_cache/",
            ".forge-test-deps-",
        ))
        or name == ".DS_Store"
        for name in names
    )
