"""Generate the change log from git history.

Writes CHANGELOG.md (commits grouped by version tag) and, with --metadata,
refreshes the ``changelog=`` entry of the plugin's metadata.txt.
"""

import argparse
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
METADATA = ROOT / "dynadjustplugin" / "metadata.txt"
CHANGELOG = ROOT / "CHANGELOG.md"
MAX_METADATA_RELEASES = 10
_TAG = re.compile(r"^v(\d+(?:\.\d+)*)$")

Release = tuple[str, str, list[str]]


def _git(*args: str) -> str:
    return subprocess.run(
        ["git", *args],
        cwd=ROOT,
        check=True,
        capture_output=True,
        text=True,
        encoding="utf-8",
    ).stdout


def _tags() -> list[str]:
    tags = [tag for tag in _git("tag").split() if _TAG.match(tag)]
    return sorted(tags, key=lambda tag: tuple(int(p) for p in tag[1:].split(".")))


def _commits(start: str | None, end: str) -> list[str]:
    revision = "{}..{}".format(start, end) if start else end
    subjects = _git("log", "--no-merges", "--format=%s", revision).splitlines()
    return [subject.strip() for subject in subjects if subject.strip()]


def collect_releases() -> list[Release]:
    """Releases newest first as (title, date, commit subjects)."""
    releases: list[Release] = []
    previous = None
    for tag in _tags():
        date = _git("log", "-1", "--format=%as", tag).strip()
        releases.append((tag, date, _commits(previous, tag)))
        previous = tag
    unreleased = _commits(previous, "HEAD")
    if unreleased:
        releases.append(("Unreleased", "", unreleased))
    releases.reverse()
    return [release for release in releases if release[2]]


def render_markdown(releases: list[Release]) -> str:
    lines = [
        "# Changelog",
        "",
        "Generated from git history by `scripts/generate_changelog.py`.",
        "",
    ]
    for title, date, commits in releases:
        lines.append("## {}{}".format(title, " - " + date if date else ""))
        lines.append("")
        lines.extend("- " + subject for subject in commits)
        lines.append("")
    return "\n".join(lines)


def render_metadata(releases: list[Release]) -> str:
    lines = []
    for title, _date, commits in releases[:MAX_METADATA_RELEASES]:
        lines.append(title)
        lines.extend("  - " + subject for subject in commits)
    return "changelog=" + "\n    ".join(lines) + "\n"


def update_metadata(releases: list[Release]) -> None:
    text = METADATA.read_text(encoding="utf-8")
    # Drop the commented placeholder and any previous generated entry.
    text = re.sub(r"(?m)^#\s*changelog=.*\n", "", text)
    text = re.sub(r"(?ms)^changelog=.*?(?=^\S|^#|\Z)", "", text)
    entry = render_metadata(releases)
    if re.search(r"(?m)^# Tags are", text):
        text = re.sub(r"(?m)^(# Tags are)", lambda m: entry + "\n" + m.group(1), text, 1)
    else:
        text = text.rstrip("\n") + "\n" + entry
    METADATA.write_text(text, encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--metadata",
        action="store_true",
        help="also update the changelog entry in dynadjustplugin/metadata.txt",
    )
    arguments = parser.parse_args()
    releases = collect_releases()
    CHANGELOG.write_text(render_markdown(releases), encoding="utf-8")
    if arguments.metadata:
        update_metadata(releases)


if __name__ == "__main__":
    main()
