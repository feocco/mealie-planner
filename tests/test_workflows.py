import re
from pathlib import Path

WORKFLOWS = Path(".github/workflows")
PINNED_USE = re.compile(r"@[0-9a-f]{40}\b")
FLOATING_USE = re.compile(r"uses:\s+\S+@(v\d[\w.]*|main|master|HEAD)\b")


def test_actions_are_pinned_to_commit_shas() -> None:
    workflow_paths = sorted(WORKFLOWS.glob("*.yml"))
    assert workflow_paths
    for path in workflow_paths:
        text = path.read_text()
        assert FLOATING_USE.search(text) is None, path.name
        uses = [line for line in text.splitlines() if "uses:" in line]
        assert uses, path.name
        for line in uses:
            assert PINNED_USE.search(line), line


def test_pull_request_ci_runs_pytest() -> None:
    text = (WORKFLOWS / "tests.yml").read_text()
    assert "pull_request:" in text
    assert "pytest" in text


def test_latest_retag_requires_a_successful_pytest_job() -> None:
    text = (WORKFLOWS / "container.yml").read_text()
    assert "pull_request:" in text
    assert ".venv/bin/pytest" in text
    assert "needs: test" in text
    assert "needs.test.result == 'success'" in text
    assert "python3 -m mealie_planner.image_tags" in text
    assert ":latest" not in text


def test_homelab_functions_dependency_is_pinned() -> None:
    text = Path("pyproject.toml").read_text()
    assert "refs/heads/main.zip" not in text
    assert "13efe00e37d3b4e3c8a238304813eaeb528e00e3.zip" in text
