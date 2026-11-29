from __future__ import annotations

import os
import sys

MAIN_REF = "refs/heads/main"


def image_tags(*, image: str, sha: str, ref: str) -> list[str]:
    """Tags for a tested commit. `:latest` moves only for the main branch."""
    if not image or not sha:
        raise ValueError("image name and commit SHA are required")
    tags = [f"{image}:{sha}"]
    if ref == MAIN_REF:
        tags.append(f"{image}:latest")
    return tags


def main() -> None:
    try:
        tags = image_tags(
            image=os.environ["IMAGE_NAME"],
            sha=os.environ["GITHUB_SHA"],
            ref=os.environ.get("GITHUB_REF", ""),
        )
    except (KeyError, ValueError) as exc:
        print(f"image tags: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    sys.stdout.write("tags<<EOF\n")
    sys.stdout.write("\n".join(tags))
    sys.stdout.write("\nEOF\n")


if __name__ == "__main__":
    main()
