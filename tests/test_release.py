"""The release side of the project: the release scripts (scripts/), the workflows' rules, and the places that
must agree with each other.

- release_notes.py: the tag must be a date version and match manifest.json and CHANGELOG.md; the notes give the
  zip's address and absolute links.
- build_package.py and check_package.py: the zip is repeatable byte for byte, and every broken zip is refused.
- publish_gitea_release.py: against a fake Gitea server, including where the token may be sent and which files
  may be uploaded.
- plan_github_releases.py: which releases GitHub still needs, oldest first, and which one is Latest.
- The workflows: no telemetry, bash as the shell, nothing from GitHub in Gitea's, everything pinned.
- The minimum Home Assistant version is the same everywhere it's written down.

These scripts run in both release workflows, so a mistake here would stop or spoil a release.
"""

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import threading
import zipfile

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_package  # noqa: E402,I001  (scripts/ is put on the path just above)
import check_coverage  # noqa: E402
import check_package  # noqa: E402
import plan_github_releases  # noqa: E402
import publish_gitea_release  # noqa: E402
import release_notes  # noqa: E402

DOMAIN = "nationalgrid"
REPO = "soullink9/HA-Marketplace-National-Grid"
ZIP = f"{DOMAIN}.zip"
VERSION = json.loads((ROOT / "custom_components" / DOMAIN / "manifest.json").read_text())["version"]
WORKFLOWS = sorted((ROOT / ".github" / "workflows").glob("*.yml")) + sorted(
    (ROOT / ".gitea" / "workflows").glob("*.yml")
)


def run_script(name, *args, cwd=None, env=None):
    """Run one of the scripts as the workflows do."""
    return subprocess.run(
        [sys.executable, str(ROOT / "scripts" / name), *map(str, args)],
        capture_output=True,
        text=True,
        cwd=cwd,
        env=env,
    )


# --- release_notes.py ----------------------------------------------------------------------------------------
def repository_copy(tmp_path):
    """The files release_notes.py reads, copied somewhere a test can change them."""
    for path in ["scripts/release_notes.py", "CHANGELOG.md", "hacs.json", f"custom_components/{DOMAIN}/manifest.json"]:
        (tmp_path / path).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, tmp_path / path)
    return tmp_path


def notes_for(tag, tmp_path, root=ROOT):
    """Run release_notes.py (from `root`) for a tag; returns (exit code, stdout, stderr, notes)."""
    notes = tmp_path / "notes.md"
    result = subprocess.run(
        [sys.executable, str(root / "scripts" / "release_notes.py"), tag, REPO, str(notes)],
        capture_output=True,
        text=True,
    )
    return result.returncode, result.stdout, result.stderr, notes.read_text() if notes.exists() else ""


def test_version_is_a_date():
    """manifest.json carries a date version (YYYY.M.D, no leading zeros, optional same-day number)."""
    assert release_notes.VERSION_TAG.fullmatch(f"v{VERSION}"), VERSION


def test_notes(tmp_path):
    """The integration's own version: notes written, with the install steps, the changelog and absolute links."""
    code, out, err, notes = notes_for(f"v{VERSION}", tmp_path)
    assert code == 0, err
    assert out == f"title=V{VERSION}\n"
    assert f"https://github.com/{REPO}/releases/download/v{VERSION}/{ZIP}" in notes and "Marketplace" in notes
    assert "## What's in it" in notes and release_notes.changelog_section(VERSION) in notes
    assert not re.search(r"\]\((?!https?:|#)", notes), "a relative link would break on the release page"
    assert notes_for(f"V{VERSION}", tmp_path)[0] == 0  # a capital V works too


@pytest.mark.parametrize(
    "tag",
    [
        "v1.3.4",
        "v2026.01.05",
        "v2026.11.29.1",
        "v2026.13.1",
        "v2026.11.32",
        "v2026.11.29-R2",
        "2026.11.29",
        "v2026.11.29.02",
        "v2026.11.29 ",
        "v2026.11.29;rm",
        "v26.11.29",
    ],
)
def test_tags_refused(tag, tmp_path):
    """Anything but a strict date version is refused before it can reach a file name or an API."""
    code, _, err, _ = notes_for(tag, tmp_path)
    assert code != 0 and "date version" in err


def test_tag_must_match_manifest_and_changelog(tmp_path):
    """Another version, or one without its own changelog section, is refused."""
    code, _, err, _ = notes_for("v2030.1.1", tmp_path)
    assert code != 0 and "isn't the integration's version" in err

    copy = repository_copy(tmp_path / "repo")
    changelog = copy / "CHANGELOG.md"
    changelog.write_text(changelog.read_text().replace(f"## {VERSION}\n", f"## {VERSION}.2\n", 1))
    code, _, err, _ = notes_for(f"v{VERSION}", tmp_path, copy)
    assert code != 0 and "no section" in err  # 2026.11.29 doesn't take 2026.11.29.2's section


def test_version_order():
    """Versions sort by number, part by part, with a same-day release after the first of that day."""
    tags = ["v2026.11.29.10", "v2026.12.1", "v2026.11.29", "v2026.11.9", "v2026.11.29.2"]
    assert sorted(tags, key=release_notes.version_key) == [
        "v2026.11.9",
        "v2026.11.29",
        "v2026.11.29.2",
        "v2026.11.29.10",
        "v2026.12.1",
    ]


# --- build_package.py and check_package.py --------------------------------------------------------------------
def make_zip(path, files):
    """A zip with the given {name: content}."""
    with zipfile.ZipFile(path, "w") as archive:
        for member, data in files.items():
            archive.writestr(member, data)
    return path


@pytest.fixture(scope="module")
def built():
    """The real build's files, as {name: bytes}, to make broken copies of."""
    zip_path = build_package.build()
    with zipfile.ZipFile(zip_path) as archive:
        return {name: archive.read(name) for name in archive.namelist()}


def test_real_build(built):
    """The real build passes the install check, is repeatable byte for byte, and dist/ holds only the release files."""
    first = (ROOT / "dist" / ZIP).read_bytes()
    assert check_package.problems_in(ROOT / "dist" / ZIP) == []
    assert build_package.build().read_bytes() == first
    sums = (ROOT / "dist" / build_package.CHECKSUMS).read_text()
    assert sums == f"{hashlib.sha256(first).hexdigest()}  {ZIP}\n"
    assert sorted(path.name for path in (ROOT / "dist").iterdir()) == sorted([ZIP, build_package.CHECKSUMS])
    assert all(name.startswith(f"{DOMAIN}/") for name in built)
    assert not any("__pycache__" in name for name in built)
    assert f"{DOMAIN}/LICENSE" in built


def broken_zips(good):
    """Every kind of broken zip, by what's wrong with it."""
    manifest = json.loads(good[f"{DOMAIN}/manifest.json"])
    yield "files not inside the folder", {name.split("/", 1)[1]: data for name, data in good.items()}
    yield "another version", {**good, f"{DOMAIN}/manifest.json": json.dumps({**manifest, "version": "2020.1.1"})}
    yield "another domain", {**good, f"{DOMAIN}/manifest.json": json.dumps({**manifest, "domain": "other"})}
    yield "__pycache__", {**good, f"{DOMAIN}/__pycache__/const.cpython-314.pyc": b"\0"}
    yield "a path climbing out", {**good, f"{DOMAIN}/../evil.py": b""}
    for missing in ("brand/icon.png", "brand/icon@2x.png", "LICENSE"):
        yield f"no {missing}", {name: data for name, data in good.items() if name != f"{DOMAIN}/{missing}"}
    yield "icon the wrong size", {**good, f"{DOMAIN}/brand/icon.png": good[f"{DOMAIN}/brand/icon@2x.png"]}
    yield "icon that isn't a PNG", {**good, f"{DOMAIN}/brand/icon@2x.png": b"GIF89a" + b"\0" * 40}


def test_broken_zips_refused(built, tmp_path):
    """Each broken zip is refused, and so is a web page saved as .zip."""
    for what, files in broken_zips(built):
        assert check_package.problems_in(make_zip(tmp_path / "broken.zip", files)), what
    (tmp_path / "page.zip").write_text("<html>release page</html>")
    assert check_package.problems_in(tmp_path / "page.zip")


# --- publish_gitea_release.py against a fake Gitea ---------------------------------------------------------------
class FakeGitea(BaseHTTPRequestHandler):
    """Just enough of Gitea's release API: releases by tag, create, edit, delete and upload attachments."""

    releases = {}
    calls = []
    uploads = {}  # asset id -> (bytes, sent as "attachment", content type)
    next_id = 1

    def log_message(self, *args):
        """Keep the test's output to its results."""

    def reply(self, code, body=None):
        """Send a JSON reply."""
        data = json.dumps(body).encode() if body is not None else b""
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_any(self):
        """Every method: check the token, then act like Gitea's release endpoints."""
        base = "/api/v1/repos/owner/repo"
        path = self.path.split("?")[0]
        length = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(length) if length else b""
        FakeGitea.calls.append((self.command, self.path, self.headers.get("Authorization")))
        if self.headers.get("Authorization") != "token secret":
            return self.reply(401, {"message": "token is required", "echo": "BODY-SHOULD-NOT-BE-PRINTED"})
        if path.startswith("/api/v1/repos/owner/moved/"):  # a repository that answers with a redirect
            self.send_response(301)
            self.send_header("Location", path.replace("/owner/moved/", "/owner/repo/"))
            self.send_header("Content-Length", "0")
            return self.end_headers()
        if not path.startswith(base):
            return self.reply(404, {"message": "not found"})
        path = path[len(base) :]
        if self.command == "GET" and path.startswith("/releases/tags/"):
            tag = path.rsplit("/", 1)[1]
            found = [release for release in FakeGitea.releases.values() if release["tag_name"] == tag]
            if found:
                return self.reply(200, found[0])
            return self.reply(404, {"message": "release not found"})
        if self.command == "POST" and path == "/releases":
            release = {**json.loads(body), "id": FakeGitea.next_id, "assets": []}
            FakeGitea.releases[release["id"]] = release
            FakeGitea.next_id += 1
            return self.reply(201, release)
        match = re.fullmatch(r"/releases/(\d+)(/assets(?:/(\d+))?)?", path)
        if not match or int(match[1]) not in FakeGitea.releases:
            return self.reply(404, {"message": "not found"})
        release = FakeGitea.releases[int(match[1])]
        if self.command == "PATCH" and not match[2]:
            release.update(json.loads(body))
            return self.reply(200, release)
        if self.command == "DELETE" and match[3]:
            release["assets"] = [asset for asset in release["assets"] if asset["id"] != int(match[3])]
            return self.reply(204)
        if self.command == "POST" and match[2] and not match[3]:
            boundary = self.headers["Content-Type"].split("boundary=")[1].encode()
            part = body.split(b"--" + boundary)[1]
            head, content = part.split(b"\r\n\r\n", 1)
            name = self.path.split("name=")[1]
            asset = {"id": FakeGitea.next_id, "name": name}
            content_type = re.search(rb"Content-Type: ([^\r]+)", head)[1].decode()
            FakeGitea.uploads[asset["id"]] = (content[:-2], b'name="attachment"' in head, content_type)
            FakeGitea.next_id += 1
            release["assets"].append(asset)
            return self.reply(201, asset)
        return self.reply(405, {"message": "method not allowed"})

    do_GET = do_POST = do_PATCH = do_DELETE = handle_any


@pytest.fixture
def gitea(built, tmp_path, socket_enabled):
    """A fake Gitea on loopback (so sockets are allowed here), the release files, notes, and a function that runs the publisher against it."""
    FakeGitea.releases, FakeGitea.calls, FakeGitea.uploads, FakeGitea.next_id = {}, [], {}, 1
    server = ThreadingHTTPServer(("127.0.0.1", 0), FakeGitea)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{server.server_port}"
    files = [ROOT / "dist" / ZIP, ROOT / "dist" / build_package.CHECKSUMS]
    notes = tmp_path / "notes.md"
    notes.write_text("the notes")
    # The fake Gitea is plain http on loopback, which is accepted as a local address
    env = {
        **os.environ,
        "GITHUB_SERVER_URL": "https://gitea.example.invalid",
        "GITEA_INTERNAL_URL": url,
        "GITHUB_REPOSITORY": "owner/repo",
        "RELEASE_TOKEN": "secret",
    }

    def publish(title="V2026.11.29", extra_env=None, upload=files, tag="v2026.11.29"):
        return run_script(
            "publish_gitea_release.py", tag, "abc123", title, notes, *upload, env={**env, **(extra_env or {})}
        )

    publish.url, publish.files = url, files
    yield publish
    server.shutdown()


def the_release():
    """The one release the fake Gitea holds (or an empty dict)."""
    return next(iter(FakeGitea.releases.values()), {})


def test_publish_creates_then_updates(gitea):
    """A new release is created on the released commit with its files; running again updates it in place."""
    result = gitea()
    release = the_release()
    assert result.returncode == 0, result.stderr
    assert release["tag_name"] == "v2026.11.29" and release["target_commitish"] == "abc123"
    assert release["name"] == "V2026.11.29" and release["body"] == "the notes" and release["prerelease"] is False
    uploaded = {asset["name"]: FakeGitea.uploads[asset["id"]] for asset in release["assets"]}
    assert sorted(uploaded) == sorted(path.name for path in gitea.files)
    assert all(uploaded[path.name][:2] == (path.read_bytes(), True) for path in gitea.files)
    assert uploaded[ZIP][2] == "application/zip" and uploaded[build_package.CHECKSUMS][2] == "text/plain"
    assert all(auth == "token secret" for _, _, auth in FakeGitea.calls)

    result = gitea("V2026.11.29 again")
    assert result.returncode == 0 and len(FakeGitea.releases) == 1 and the_release()["name"] == "V2026.11.29 again"
    assert sorted(asset["name"] for asset in the_release()["assets"]) == sorted(path.name for path in gitea.files)


def test_publish_refusals(gitea, tmp_path):
    """A refused token, a redirect, bad addresses, bad tags and stray files all stop the publisher safely."""
    result = gitea(extra_env={"RELEASE_TOKEN": "wrong"})
    assert result.returncode != 0 and "401" in result.stderr and "BODY-SHOULD-NOT-BE-PRINTED" not in result.stderr
    calls = len(FakeGitea.calls)
    result = gitea(extra_env={"GITHUB_REPOSITORY": "owner/moved"})
    assert result.returncode != 0 and len(FakeGitea.calls) == calls + 1  # the redirect isn't followed

    calls = len(FakeGitea.calls)
    stray = tmp_path / "secrets.txt"
    stray.write_text("not a release file")
    refused = [
        {"extra_env": {"GITHUB_SERVER_URL": "http://8.8.8.8", "GITEA_INTERNAL_URL": ""}},
        {"extra_env": {"GITEA_INTERNAL_URL": "http://8.8.8.8:3000"}},
        {"extra_env": {"GITEA_INTERNAL_URL": "https://user:pw@gitea.example.com"}},
        {"extra_env": {"GITEA_INTERNAL_URL": "https://gitea.example.com/?x=1"}},
        {"extra_env": {"GITEA_INTERNAL_URL": "https://gitea.example.com/#x"}},
        {"extra_env": {"GITEA_INTERNAL_URL": "gitea.example.com"}},
        {"extra_env": {"GITEA_INTERNAL_URL": "ftp://gitea.example.com"}},
        {"upload": [*gitea.files, stray]},
        {"upload": [tmp_path / "evil" / ZIP]},
        {"upload": [*gitea.files, gitea.files[0]]},
        {"tag": "v1.9.0"},
        {"tag": "v2026.11.29-beta"},
    ]
    for case in refused:
        result = gitea(**case)
        assert result.returncode != 0 and "Not publishing" in result.stderr, case
    assert len(FakeGitea.calls) == calls, "each refusal comes before any call to Gitea"

    result = gitea(extra_env={"RELEASE_TOKEN": ""})
    assert result.returncode != 0 and "RELEASE_TOKEN" in result.stderr
    result = gitea(upload=[])
    assert result.returncode != 0 and "Nothing to upload" in result.stderr


def test_publish_to_local_gitea_address(gitea):
    """Gitea's own address is plain http on the runner's network, with no GITEA_INTERNAL_URL: published."""
    result = gitea("V2026.11.29 local", {"GITHUB_SERVER_URL": gitea.url, "GITEA_INTERNAL_URL": ""})
    assert result.returncode == 0 and the_release()["name"] == "V2026.11.29 local"


@pytest.mark.parametrize(
    ("url", "accepted"),
    [
        ("https://gitea.example.com", True),
        ("http://127.0.0.1:3000", True),
        ("http://10.0.0.5", True),
        ("http://[::1]:3000", True),
        ("http://gitea-server:3000", True),
        ("http://gitea.lan:3000", True),
        ("http://gitea.home.arpa", True),
        ("http://gitea.example.com", False),
        ("http://split.example.com", False),
        ("http://unknown.example.com", False),
        ("http://8.8.8.8", False),
    ],
)
def test_where_the_token_may_go(url, accepted, monkeypatch):
    """http is fine only when every address a name has is on the local network."""
    dns = {
        "gitea.lan": ["192.168.1.10"],
        "gitea.home.arpa": ["fd00::10", "10.0.0.7"],
        "gitea.example.com": ["93.184.215.14"],
        "split.example.com": ["192.168.1.10", "93.184.215.14"],
    }

    def fake_getaddrinfo(host, *args, **kwargs):
        if host not in dns:
            raise socket.gaierror("not found")
        return [(socket.AF_INET, socket.SOCK_STREAM, 6, "", (address, 0)) for address in dns[host]]

    monkeypatch.setattr(socket, "getaddrinfo", fake_getaddrinfo)
    try:
        result = publish_gitea_release.checked_server(url, "GITHUB_SERVER_URL") == url
    except ValueError:
        result = False
    assert result is accepted


# --- plan_github_releases.py ----------------------------------------------------------------------------------
def test_plan():
    """Missing and draft releases are planned oldest first; Latest goes only to the newest version."""
    plan = plan_github_releases.plan
    tags = ["v1.3.4", "v2026.11.29", "v2026.11.29.2", "v2026.11.30", "v2026.12.1", "latest", "v2026.11.29.1"]
    releases = [{"tagName": "v2026.11.29", "isDraft": False}, {"tagName": "v2026.11.30", "isDraft": True}]
    planned, skipped = plan(tags, releases)
    assert [entry["tag"] for entry in planned] == ["v2026.11.29.2", "v2026.11.30", "v2026.12.1"] and not skipped
    assert [entry["tag"] for entry in planned if entry["latest"]] == ["v2026.12.1"]
    assert plan(["v2026.11.29"], [{"tagName": "v2026.11.29", "isDraft": False}]) == ([], [])
    planned, _ = plan(["v2026.11.9", "v2026.11.10"], [{"tagName": "v2026.11.10", "isDraft": False}])
    assert planned == [{"tag": "v2026.11.9", "latest": False}]  # an older version published late isn't Latest
    planned, skipped = plan(["v2026.11.1", "v2026.11.2"], [], buildable=lambda tag: tag != "v2026.11.1")
    assert skipped == ["v2026.11.1"] and [entry["tag"] for entry in planned] == ["v2026.11.2"]


def test_plan_script(tmp_path):
    """The script itself, in a real repository: an old tag from before scripts/, then two releases, one published."""
    repo = tmp_path
    git = ["git", "-C", str(repo), "-c", "user.name=Test", "-c", "user.email=test@example.invalid"]
    subprocess.run([*git, "init", "-q"], check=True)
    subprocess.run([*git, "commit", "-q", "--allow-empty", "-m", "old"], check=True)
    subprocess.run([*git, "tag", "v2026.1.1"], check=True)
    (repo / "scripts").mkdir()
    (repo / "scripts" / "release_notes.py").write_text("")
    subprocess.run([*git, "add", "."], check=True)
    subprocess.run([*git, "commit", "-q", "-m", "scripts"], check=True)
    subprocess.run([*git, "tag", "v2026.2.1"], check=True)
    subprocess.run([*git, "tag", "v2026.2.1.2"], check=True)
    (repo / "releases.json").write_text(json.dumps([{"tagName": "v2026.2.1", "isDraft": False}]))
    outputs = repo / "outputs.txt"
    result = run_script("plan_github_releases.py", "releases.json", outputs, cwd=repo)
    assert result.returncode == 0, result.stderr
    assert outputs.read_text() == 'releases=[{"tag": "v2026.2.1.2", "latest": true}]\n'
    assert "::warning::v2026.1.1" in result.stdout


# --- the workflows ----------------------------------------------------------------------------------------------
def top_level(text, key):
    """The body of a top-level YAML block (`key:` at the start of a line) as text."""
    match = re.search(rf"^{key}:\n((?:[ #].*\n|\n)*?)(?=^\S)", text, re.MULTILINE)
    return match.group(1) if match else ""


def test_no_telemetry():
    """Every workflow turns telemetry off for the whole run, before any job, so no step can miss it."""
    assert len(WORKFLOWS) == 5
    for path in WORKFLOWS:
        env = top_level(path.read_text(), "env")
        assert re.search(r'^  GH_TELEMETRY: "false"$', env, re.MULTILINE), path.name
        assert re.search(r'^  DO_NOT_TRACK: "1"$', env, re.MULTILINE), path.name


def test_bash_everywhere():
    """Every workflow runs its steps with bash, and every shell script uses bash with strict mode."""
    for path in WORKFLOWS:
        assert "  run:\n    shell: bash" in top_level(path.read_text(), "defaults"), path.name
    for script in (ROOT / "scripts").glob("*.sh"):
        lines = script.read_text().splitlines()
        assert lines[0] == "#!/usr/bin/env bash" and "set -euo pipefail" in lines, script.name
        assert os.access(script, os.X_OK), f"{script.name} isn't executable"


def test_gitea_needs_nothing_from_github():
    """Gitea's workflows use no actions, and run in an image pinned by digest."""
    for path in sorted((ROOT / ".gitea" / "workflows").glob("*.yml")):
        text = path.read_text()
        assert not re.search(r"^\s*(- )?uses:", text, re.MULTILINE), path.name
        images = re.findall(r"image: (\S+)", text)
        assert images and all(re.fullmatch(r"python:3\.14-\w+@sha256:[0-9a-f]{64}", image) for image in images)


def test_github_actions_pinned():
    """Every GitHub action is pinned by a full commit SHA, and actions/checkout only runs where no PR can start it."""
    for path in sorted((ROOT / ".github" / "workflows").glob("*.yml")):
        text = path.read_text()
        for action in re.findall(r"uses: (\S+)", text):
            assert re.fullmatch(r"[\w./-]+@[0-9a-f]{40}", action), f"{path.name}: {action}"
        if "pull_request" in top_level(text, "on"):
            assert "uses: actions/checkout" not in text, path.name


def test_minimum_home_assistant_agrees():
    """hacs.json, the README, Installation and CONTRIBUTING name the same oldest Home Assistant."""
    minimum = json.loads((ROOT / "hacs.json").read_text())["homeassistant"]
    assert re.fullmatch(r"\d{4}\.\d{1,2}\.0", minimum)
    short = minimum.removesuffix(".0")
    needs = f"**Needs:** Home Assistant {short} or newer"
    assert needs in (ROOT / "README.md").read_text()
    assert needs in (ROOT / "docs" / "Installation.md").read_text()
    marketplace = (ROOT / "CONTRIBUTING.md").read_text().split("### The Marketplace", 1)[1].split("\n##", 1)[0]
    assert minimum in marketplace


def test_docs_linked_from_readme():
    """Every page in docs/ is in the README's Documentation table."""
    readme = (ROOT / "README.md").read_text()
    for page in (ROOT / "docs").glob("*.md"):
        assert f"(docs/{page.name})" in readme, page.name


def test_coverage_minimums():
    """check_coverage.py names every file under 95%, a config flow under 100%, and an empty report."""

    def report(**percents):
        return {
            "files": {
                f"custom_components/nationalgrid/{name}.py": {"summary": {"percent_covered": percent}}
                for name, percent in percents.items()
            }
        }

    assert check_coverage.problems_in(report(coordinator=95.1, config_flow=100.0)) == []
    problems = check_coverage.problems_in(report(coordinator=94.9, sensor=99.0, config_flow=99.5))
    assert len(problems) == 2 and "coordinator.py: 94.9%" in problems[1] and "config_flow.py" in problems[0]
    assert check_coverage.problems_in({"files": {}}) == ["the coverage report lists no files"]
