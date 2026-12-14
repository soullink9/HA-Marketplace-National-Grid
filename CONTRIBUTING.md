# Contributing to NG

Thanks for helping. This page is for anyone changing the code: how to check a change, the standards every change
keeps, how to write commits, and how a release is made. [Development](docs/Development.md) explains how the code
works and where things live.

## Checking a change

Everything runs on Python 3.14, the version Home Assistant 2026.11 runs on.

```sh
python -m pip install --require-hashes --only-binary=:all: -r requirements-ci.txt
python -m pip install -r requirements_test.txt
ruff check && ruff format --check
mypy
mkdir -p dist && pytest --cov=custom_components/nationalgrid --cov-report=json:dist/coverage.json
python3 scripts/check_coverage.py dist/coverage.json
python3 scripts/build_package.py
```

`scripts/install_checks.sh` and `scripts/check.sh` do exactly that, and are what every workflow runs, on Gitea and
on GitHub. If your Python is older, use `uv venv -p 3.14 .venv`, `uv pip install --python .venv -r
requirements_test.txt`, and run `.venv/bin/mypy` and `.venv/bin/pytest`. Home Assistant's hassfest and the Marketplace's HACS action run
only on GitHub, after a push.

## Standards for every change

- **Readable over clever.** Write code a newcomer can follow on the first read. Prefer a few plain lines with a named
  variable to a dense one-liner or a nested conditional expression.
- **Comment the why.** Every function and class has a docstring. Comments explain non-obvious reasons (a quirk of
  National Grid's data, a Home Assistant rule, a deliberate trade-off), not what each line does.
- **Consistent names.** The same words for the same things, Home Assistant's conventions for entities and config
  entries, `snake_case` in Python.
- **Docs in step.** README, `docs/`, docstrings, comments and `CHANGELOG.md` change in the same commit as the code
  they describe. `docs/Privacy.md` lists every host the integration contacts.
- **Tests green, behaviour kept.** Every bug fix adds the situation that caused it as a test, and every file keeps
  over 95% test coverage (the config flow 100%).
- **Fully typed.** Every function has type hints and mypy passes with Home Assistant core's strict settings. The
  integration meets Home Assistant's quality scale up to Platinum; `quality_scale.yaml` records each rule, and a
  change that affects one updates it (see [Development](docs/Development.md#quality-scale)).
- **No new dependencies without approval.** Not in `manifest.json`, the test requirements or CI. Ask in an issue
  first. The integration needs only py-nationalgrid.
- **No telemetry, ever.** Not in the integration, its dependencies, the workflows or the scripts. Every workflow sets
  `GH_TELEMETRY: "false"` and `DO_NOT_TRACK: "1"` (`tests/test_release.py` checks it); check any new tool, action or
  dependency for telemetry, turn it off, and add it to the table in `docs/Privacy.md`.
- **Validate everything from National Grid.** A value that isn't a finite number is skipped; one bad record never
  fails the whole update. Never log credentials, account numbers or raw replies: errors are logged by type and HTTP
  status only.
- **Never rename an ID people depend on.** The statistic IDs (`nationalgrid:<service point>_energy`, `_return`,
  `_cost`, `_compensation`), the sensors' unique IDs (`<service point>_power` and so on) and translation keys keep
  people's dashboards and history. Changing one is a breaking change.
- **Running totals must always add up.** Any change that rewrites past hours rewrites every row after them too, and
  hour math is done in UTC (`_hour()` in `coordinator.py`).

### Test layout

Tests use pytest with pytest-homeassistant-custom-component, which runs a real Home Assistant in the test process:

```text
tests/
  conftest.py              fixtures: custom integrations and the recorder on, the fake National Grid, a config entry
  fake_national_grid.py    the fake National Grid, answering like py-nationalgrid
  fixtures/                National Grid replies (JSON)
  test_init.py             setup, unload, retries, re-authentication, meters added and removed
  test_config_flow.py      every flow and error path
  test_sensor.py           every entity
  test_diagnostics.py      the download, redacted
  test_<subject>.py        everything else (the simulation, bad data, translations)
  test_release.py          the release scripts, the workflows' rules, the minimum Home Assistant version
```

Set the integration up the way Home Assistant does (`MockConfigEntry(...).add_to_hass(hass)`, then
`hass.config_entries.async_setup`), read entities through `hass.states`, and fake National Grid by patching the
client, never with real network access.

### The Marketplace

`hacs.json` is the Marketplace's file: the name it lists and the oldest Home Assistant it installs on,
`"homeassistant": "2026.11.0"`. That version is written down in four places that must agree: `hacs.json`, the
README's **Needs** line, the one in `docs/Installation.md`, and this section; `tests/test_release.py` checks them.
`hacs.json` doesn't set `zip_release`: the Marketplace installs `custom_components/nationalgrid/` from the tagged
source, and the release zip is for installing by hand.

### Only the latest Home Assistant

The integration targets only the current Home Assistant release. When a new one comes out, raise the minimum
everywhere above, remove anything kept only for older versions rather than adding compatibility code, and opt in to
new Home Assistant behaviour straight away (such as the in-place entity ID change in `entity.py`).

## Commits

[Conventional Commits](https://www.conventionalcommits.org/), imperative, lower case after the type: `feat`, `fix`,
`ci`, `docs`, `refactor`, `test` or `chore`. A breaking change adds `!` after the type and a `BREAKING CHANGE:`
paragraph. A release commit ends its subject with `, release <version>`:

```text
fix: keep the last value when National Grid is briefly unreachable, release 2026.12.3

The sensors no longer go unknown for one poll after a timeout:
- the coordinator keeps its last reads when only the real-time feed fails
- a test covers a timeout between two good polls
```

No trailers, except `Co-authored-by:` for a contributor whose work is applied.

## Releasing

Gitea is the main copy of this repository. It push-mirrors to GitHub, the public copy the Marketplace installs from,
so every link in the docs and release notes points at GitHub.

**Versions are dates:** `YYYY.M.D`, the release date in US Eastern time, with no leading zeros (`2026.1.5`, not
`2026.01.05`). A second release on the same day adds a fourth number from 2: `2026.11.29.2`. There are no
pre-releases or suffixes (`-R2` or `-beta` would sort below the plain version in Home Assistant and the Marketplace).
The only version number is in `manifest.json`. The changelog's headings before the switch (`## 1.3.4 (2026-11-26)`)
stay as they were.

To cut a release:

1. Make the change, with its docs and tests.
2. Bump `version` in `custom_components/nationalgrid/manifest.json`.
3. Add `## <version>` at the top of [CHANGELOG.md](CHANGELOG.md) (moving anything under `## Unreleased` into it):
   user-facing bullets first, developer-only changes under `### Repository`.
4. Run every check above.
5. Commit on `main` (`..., release <version>`), and tag it: `git tag -a v<version> -m "NG <version>"`.
6. Push both to Gitea: `git push origin main v<version>`. Push `main` with (or before) the tag, never the tag alone.

Then:

- Gitea's **Release** workflow (`.gitea/workflows/release.yml`) checks the tag is a date version that matches the
  manifest and the changelog, runs every check, builds `nationalgrid.zip` and `SHA256SUMS`, and publishes the Gitea
  release (title `V<version>`, notes from the changelog). **Actions → Release → Run workflow** with the version does
  the same and creates the tag.
- Gitea's push mirror (on push, and every 8 hours) carries the commits and the tag to GitHub. Every mirror push starts
  GitHub's **Release** workflow, which publishes each version tag that has no GitHub release yet, oldest first, with
  the same files, title and notes. That's what the Marketplace offers as an update.

**Doc-only changes are not released.** A change that touches only documentation (README, `docs/`, the root `.md`
files) is a plain `docs: ...` commit on `main`, with no version bump and no tag; worthwhile ones get a bullet under
`## Unreleased` → `### Repository` in the changelog. If a change touches docs and anything else, it's a release.

**Pinning.** GitHub actions are pinned by full commit SHA with the tag (or branch and date) in a comment, the Gitea
image by digest, ruff by version and wheel hashes (`requirements-ci.txt`), and the test package exactly
(`requirements_test.txt`). To update one, look up the new SHA, digest or hashes, read what changed (including any
telemetry), replace every occurrence (`grep -rn` the old value) and ship it as a maintenance release.

**Keep every tag on Gitea.** The push mirror makes GitHub's tags match Gitea's, so a tag deleted on Gitea is deleted
on GitHub too and its release turns into a draft. Never move or delete a pushed tag; fix forward with a new release.
Never make tags or releases on GitHub itself.

**A release doesn't appear on GitHub?** Check that the mirror has synced (Gitea: **Settings → Repository → Mirror
settings → Synchronize now**), then GitHub's **Release** workflow run; **Run workflow** there publishes every
missing release. A draft left on a tag is deleted and published again.

## Reporting bugs

[Open an issue](https://github.com/soullink9/HA-Marketplace-National-Grid/issues/new/choose) with your Home Assistant
version, the integration's version, the steps that make it happen and the log (**Settings → System → Logs**, search
for `nationalgrid`), or the diagnostics download. Remove your email, account and meter numbers from anything you
post.

Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).
