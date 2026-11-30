"""Checks a release tag against the integration's version, and writes the release's notes.

Used by both release workflows (.gitea/workflows/release.yml and .github/workflows/release.yml):
    python3 scripts/release_notes.py <tag> <owner/repo on GitHub> <notes file>
The notes always point at the public copy on GitHub, also in a release made on Gitea.

1. The tag must be a date version (section "Version numbers" in CONTRIBUTING.md): v or V, then YYYY.M.D with no
   leading zeros, and a fourth number from 2 up for a second release on the same day (v2026.11.29,
   v2026.11.29.2). Anything else is refused before it reaches a file name or an API.
2. It must name the version in manifest.json (the project's only version), and CHANGELOG.md must have a
   "## <version>" section for it. A mismatch fails the release, so a zip is never published under the wrong
   version.
3. The notes are short install steps (the Marketplace, or the zip by hand, with the zip's own download address),
   then that version's section of CHANGELOG.md. Relative links in the changelog are made absolute (at the tag) so
   they work on the release page.

Prints "title=V<version>" for the workflow's outputs. Exits non-zero, with the reason, when the release must not
go ahead. The other release scripts import VERSION_TAG and version_key from here, so every script agrees on what
a version is.
"""

import json
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parents[1]
DOMAIN = "nationalgrid"
NAME = "National Grid"  # the name the Marketplace lists it under
ZIP = f"{DOMAIN}.zip"  # the same name in every release, so .../releases/latest/download/<ZIP> always works
EXTRA_ASSETS = [  # files published next to the zip, as (file name, what it is for)
    ("SHA256SUMS", f"the SHA-256 checksum of {ZIP}; to check a download, run `sha256sum -c SHA256SUMS` next to it"),
]
# v or V, a four-digit year, month 1-12 and day 1-31 without leading zeros, and an optional same-day number from 2.
VERSION_TAG = re.compile(r"[vV]([0-9]{4})\.(1[0-2]|[1-9])\.(3[01]|[12][0-9]|[1-9])(?:\.([2-9]|[1-9][0-9]+))?")


def version_key(tag):
    """Sort key for a version tag, by number part by part (2026.11.9 < 2026.11.10 < 2026.11.10.2 < 2026.11.11)."""
    year, month, day, same_day = VERSION_TAG.fullmatch(tag).groups()
    return (int(year), int(month), int(day), int(same_day or 1))


def manifest_version():
    """The integration's version, from manifest.json."""
    manifest = ROOT / "custom_components" / DOMAIN / "manifest.json"
    return json.loads(manifest.read_text())["version"]


def minimum_home_assistant():
    """The oldest Home Assistant release the integration installs on (hacs.json), as 2026.11."""
    version = json.loads((ROOT / "hacs.json").read_text())["homeassistant"]
    return version.removesuffix(".0")


def changelog_section(version):
    """CHANGELOG.md's section for `version` (the text under "## <version>"), or None.

    The heading has to name the whole version: 2026.11.29 doesn't take 2026.11.29.2's section.
    """
    text = (ROOT / "CHANGELOG.md").read_text()
    start = re.compile(rf"^## {re.escape(version)}[ \t]*$", re.M).search(text)
    if not start:
        return None
    following = re.compile(r"^## ", re.M).search(text, start.end())
    end = following.start() if following else len(text)
    return text[start.end() : end].strip()


def absolute_links(text, repo, tag):
    """Relative links (README.md#install, docs/Installation.md...) as links to the repository at the tag."""

    def fix(match):
        target = match[2]
        if re.match(r"^[a-z]+:", target) or target.startswith("#"):
            return match[0]  # already absolute, or a link within the page
        path, _, anchor = target.partition("#")
        if path in ("", "README.md"):
            url = f"https://github.com/{repo}/tree/{tag}"
        else:
            url = f"https://github.com/{repo}/blob/{tag}/{path}"
        if anchor:
            url += "#" + anchor
        return f"[{match[1]}]({url})"

    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", fix, text)


def install_steps(repo, tag):
    """How to install this release: the Marketplace first, the zip by hand as the alternative."""
    download = f"https://github.com/{repo}/releases/download/{tag}"
    steps = (
        "## Install\n\n"
        f"- **From the Marketplace** (Home Assistant {minimum_home_assistant()} and newer): **Settings → "
        f"Marketplace**, search for **{NAME}** and install it. If it's already installed, the Marketplace offers "
        "this release as an update.\n"
        f"- **By hand:** download **{ZIP}** below ({download}/{ZIP}), unzip it into `/config/custom_components/` "
        f"(you get `/config/custom_components/{DOMAIN}/`), and restart Home Assistant.\n"
    )
    for name, description in EXTRA_ASSETS:
        steps += f"- **{name}** ({download}/{name}): {description}\n"
    return steps + "\n[Installation](docs/Installation.md) has the details.\n\n"


def main():
    """Check the tag, write the notes file, and give the workflow the release's title."""
    tag, repo, notes_file = sys.argv[1], sys.argv[2], Path(sys.argv[3])
    if not VERSION_TAG.fullmatch(tag):
        sys.exit("The tag isn't a date version such as v2026.11.29 or v2026.11.29.2: nothing is released")
    version = tag[1:]
    project = manifest_version()
    if version != project:
        sys.exit(
            f"{version} isn't the integration's version ({project}): release {project}, or change the version first"
        )
    section = changelog_section(version)
    if not section:
        sys.exit(f"CHANGELOG.md has no section for {version}: add one first")
    notes = install_steps(repo, tag) + "## What's in it\n\n" + section + "\n"
    notes_file.write_text(absolute_links(notes, repo, tag))
    print(f"title=V{version}")


if __name__ == "__main__":
    main()
