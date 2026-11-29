import pytest
from mealie_planner.image_tags import image_tags
from mealie_planner.image_tags import main as write_image_tags

IMAGE = "ghcr.io/feocco/mealie-planner"


def test_latest_moves_only_for_main() -> None:
    main_tags = image_tags(image=IMAGE, sha="abc123", ref="refs/heads/main")
    pull_tags = image_tags(image=IMAGE, sha="abc123", ref="refs/pull/2/merge")
    branch_tags = image_tags(image=IMAGE, sha="abc123", ref="refs/heads/feature")

    assert main_tags == [f"{IMAGE}:abc123", f"{IMAGE}:latest"]
    assert pull_tags == [f"{IMAGE}:abc123"]
    assert branch_tags == [f"{IMAGE}:abc123"]


def test_image_tags_cli_writes_output_without_latest_off_main(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setenv("IMAGE_NAME", IMAGE)
    monkeypatch.setenv("GITHUB_SHA", "abc123")
    monkeypatch.setenv("GITHUB_REF", "refs/heads/feature")

    write_image_tags()

    assert capsys.readouterr().out == f"tags<<EOF\n{IMAGE}:abc123\nEOF\n"


def test_image_tags_cli_refuses_a_missing_sha(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("IMAGE_NAME", IMAGE)
    monkeypatch.delenv("GITHUB_SHA", raising=False)

    with pytest.raises(SystemExit):
        write_image_tags()
