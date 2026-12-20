# Changelog

## 2026.12.20

A maintenance release that updates the dependencies. Nothing changes in how NG works or in your setup.

- Its one requirement is now py-nationalgrid 0.7.0 (was 0.6.8). It has no telemetry and only talks to National Grid's
  own servers.

### Repository

- ruff 0.17.8 (was 0.17.7) and mypy 2.5.0 (was 2.4.1), with their pins and hashes updated.
- The Gitea CI image is the current `python:3.14-trixie` digest.
- The GitHub Actions and the Home Assistant version the tests run on are already the newest, so they stay.

## 2026.12.13

The integration now meets every rule of Home Assistant's integration quality scale up to **Platinum**, the top tier.
Nothing changes in how NG works or in your setup.

- The manifest declares the Platinum tier, and `quality_scale.yaml` lists every rule as done, or exempt with the
  reason (no actions, triggers, conditions or options form, and nothing on the local network to discover).
- The code is fully typed and passes Home Assistant core's strict type checks.

### Repository

- mypy 2.4.1 (the version Home Assistant core uses, with its own requirements, pinned in `requirements_test.txt`)
  runs in `scripts/check.sh` with core's strict settings from `pyproject.toml`.
- `scripts/check.sh` now runs the tests with coverage, and the new `scripts/check_coverage.py` fails the run when
  any file is under 95% or the config flow under 100%.
- New `tests/test_quality_scale.py`: every current rule listed, every exemption explained and still true, the
  manifest's tier, and the typed config entry in every entry point.
- Real-time reads, meters and bills now have typed shapes in `coordinator.py`; the reads passed to the sensors keep
  only their start, end and value.
- `docs/Development.md` has a Quality scale section; CONTRIBUTING.md lists the new checks.

## 2026.12.12

A maintenance release after a security review of every dependency. Nothing changes in the integration itself or in
your setup.

- Its one requirement, py-nationalgrid 0.6.8, is still the newest release and has no known vulnerabilities.

### Repository

- ruff 0.17.6 → 0.17.7 (`requirements-ci.txt`, by version and wheel hashes).
- Gitea's jobs run the current `python:3.14-trixie` image, pinned by its new digest, which brings the latest Debian
  and Python security fixes.
- GitHub's actions (`actions/checkout` v7.0.1, `actions/setup-python` v7.1.0, `actions/upload-artifact` v7.0.2,
  `actions/download-artifact` v8.0.2, hassfest and the HACS action) were already at their newest commits.
- The tests still run on Home Assistant 2026.10.4 with pytest-homeassistant-custom-component 0.13.375, the newest
  release. That Home Assistant pins Pillow 12.3.0, which has published vulnerabilities fixed in 13.0.0; the tests
  never open an image, and Home Assistant 2026.11 and newer, which the integration needs, ship Pillow 13.0.0.

## 2026.11.29

Versions are now dates: this is 2026.11.29, the release after 1.3.4, and the Marketplace offers it as an update as
usual. Nothing to change in your setup.

- **Meters added to your login appear by themselves** within a day, with their sensors, without reloading. A meter
  removed from your login has its device removed (its statistics stay), and a stale device can be deleted from its
  page.
- **Reconfigure** on the integration's page lets you enter a new National Grid password before the old one stops
  working.
- **Download diagnostics** on the integration's page gives a file for bug reports, with your email, password and
  every account and meter number removed.
- The setup form explains each field, and shows "Unexpected error" for a failure that isn't a wrong password or a
  network problem (it used to say "Could not reach National Grid").
- Sensors have their own icons, and their devices link to National Grid's website.
- Renaming a sensor's entity ID now updates it in place (Home Assistant 2026.11's new behaviour).
- A failing bill-history or settled-data service is logged once, with an info line when it's back, instead of a
  warning at every retry.
- Fixes a warning Home Assistant logged each time the integration was reloaded or its sign-in was checked: it closed
  Home Assistant's web session itself instead of handing it back.
- Error messages from National Grid no longer reach Home Assistant's debug log through tracebacks of a failed
  setup; errors are named by type and HTTP status only, everywhere.
- **The licence is now MIT** (it was GPL-3.0), in `LICENSE` and in the integration folder, so it ships in the zip.

### Repository

- The tests are now a pytest suite that runs the integration inside a real Home Assistant
  (pytest-homeassistant-custom-component 0.13.375, which brings Home Assistant 2026.10.4, the newest available),
  against a fake National Grid: setup, every config flow path, sensors, diagnostics, translations, bad data and the
  nine-day simulation. The old stand-ins for Home Assistant (`tests/stubs.py`) are gone.
- Every check is a script (`scripts/install_checks.sh`, `scripts/check.sh`) that the Gitea and GitHub workflows
  both call. Every workflow runs its steps with bash.
- Gitea's jobs run in `python:3.14-trixie`, pinned by digest. GitHub's actions are pinned by commit SHA
  (`actions/checkout` v7.0.1, `actions/setup-python` v7.1.0, `actions/upload-artifact` v7.0.2,
  `actions/download-artifact` v8.0.2), and ruff by version and wheel hashes (`requirements-ci.txt`, ruff 0.17.6).
- GitHub's CI fetches with plain git instead of `actions/checkout`, which sends GitHub a report on pull requests that
  can't be turned off.
- The release scripts accept only date versions (`v2026.11.29`, `v2026.11.29.2`) and sort them by number; there are
  no pre-releases. The package check now also requires the licence and both brand icons at their exact sizes.
- New pages: `SECURITY.md`; the Code of Conduct is now the Contributor Covenant 2.1. The docs are reorganised into
  Installation, Entities, Dashboards and Automations, How the Numbers Work, Troubleshooting, Privacy (with every
  host contacted, and the telemetry checks) and Development.

## 1.3.4 (2026-11-26)

No telemetry, anywhere. Nothing changes in the integration itself, and nothing to change in your setup.

- The integration and py-nationalgrid were checked and send nothing anywhere but National Grid: no analytics,
  usage reporting or crash reporting. `docs/Privacy.md` now says so.

### Repository

- The GitHub CLI, which the GitHub release workflow uses, sends usage telemetry by default. Every workflow now turns
  it off (`GH_TELEMETRY: "false"`), along with `DO_NOT_TRACK: "1"` for any other tool that honours it, and the
  release tests check that no workflow drops either.

## 1.3.3 (2026-11-25)

Dependency updates. Nothing changes in the integration itself, and nothing to change in your setup.

- py-nationalgrid stays at 0.6.8, its latest release.

### Repository

- GitHub's workflows use `actions/checkout` v7 and `actions/setup-python` v7.
- Home Assistant's hassfest is re-pinned to its latest commit (2026-11-23). The HACS action was already on its
  latest commit.

## 1.3.2 (2026-11-22)

### Repository

- Fixes the Gitea release in 1.3.1, which stopped before publishing when Gitea's own address is plain `http://` on
  the runner's network and `GITEA_INTERNAL_URL` isn't set. Plain `http://` is now accepted for either address when
  the host can't be outside that network: a container name, localhost, a private IP address, or a name that
  resolves only to private addresses (such as `gitea.lan`). Anything public still needs `https://`.

## 1.3.1 (2026-11-22)

Hardening from a security review. Nothing to change in your setup.

- Numbers from National Grid are checked before they're used. A bill, settled reading or real-time read that holds
  something other than a finite number (missing, text, NaN or infinity) is skipped, instead of ending up in the
  Energy dashboard's statistics, where it would spoil every running total after it. Bills with negative charges are
  skipped too. Negative readings are still counted as export.
- Errors from National Grid are logged by their type and HTTP status only. The library's messages can include
  request addresses and parts of National Grid's reply, such as account numbers.
- Each release now includes **SHA256SUMS**, the checksum of `nationalgrid.zip`. To check a download, run
  `sha256sum -c SHA256SUMS` in the folder that holds both.

### Repository

- The Marketplace's HACS action and Home Assistant's hassfest are pinned to reviewed commits instead of following a
  branch. Every check job runs with a read-only token that its checkout doesn't keep.
- GitHub's release workflow runs the checks in a read-only job. A separate job, the only one that can write,
  installs nothing, rebuilds the files from the tag and publishes them only if they match what the checks built.
- The Gitea publisher sends its token only to an `https://` address (or plain `http://` to a local
  `GITEA_INTERNAL_URL`, such as a container name), follows no redirects, uploads only `nationalgrid.zip` and
  `SHA256SUMS`, and no longer prints Gitea's replies.

## 1.3.0 (2026-11-15)

**Needs Home Assistant 2026.11 or newer.** On an older version the Marketplace keeps offering 1.2.1.

- When National Grid stops accepting the saved password, the sign-in form now asks only for the new password, for
  the same email. A different login can no longer replace the entry by mistake.
- Adding a login that's already set up stops straight away, without signing in to National Grid first.
- Meters are found once when the integration starts, before the first update. If National Grid can't be reached
  then, Home Assistant retries the setup on its own.
- Sensor names now come from the translations, as Home Assistant expects. Entity IDs, unique IDs and statistic IDs
  are unchanged, so the Energy dashboard keeps its history.

### Repository

- Targets only the latest Home Assistant (2026.11): `hacs.json`, the README and the workflows say so, and code kept
  only for older versions is gone. The setup form uses Probatio, Home Assistant's validation library since 2026.9,
  instead of the `voluptuous` name that only remains as a compatibility alias. The "re-authentication successful"
  text is no longer shipped, because Home Assistant now translates it itself.
- Typed config entry, coordinator and sensor setup, the typed `DeviceInfo`, and `PARALLEL_UPDATES` for the sensors.

## 1.2.1 (2026-11-15)

- Updated py-nationalgrid to 0.6.8. When National Grid stops accepting the saved password (say, after it was
  changed on their website), Home Assistant now asks for it again, instead of logging a failed update at every poll.

### Repository

- Gitea is the main copy: its runner checks every push and publishes releases (`.gitea/workflows/`), with nothing
  downloaded from GitHub, so it keeps working when GitHub can't be reached. Gitea push-mirrors to GitHub, and every
  push from it publishes on GitHub the releases GitHub doesn't have yet, with the same files and notes, where the
  Marketplace installs from.
- The release helpers live in `scripts/` and are used by both: the version check and notes, building the zip, and
  publishing on Gitea. Every release's notes now start with how to install it.
- The release's zip is now always `nationalgrid.zip` (it had the version in its name), so
  `.../releases/latest/download/nationalgrid.zip` always gets the newest. Each zip is checked before it's published.

## 1.2.0 (2026-11-04)

- Moved to its own repository, [HA-Marketplace-National-Grid](https://github.com/soullink9/HA-Marketplace-National-Grid), so it can be installed and updated
  from the Home Assistant Marketplace (Home Assistant 2026.11 and newer). Installing by hand works as before.
- Lists its categories, so it shows up in the right place when browsing the Marketplace. No other changes to how
  the integration works.

## 1.1.1 (2026-11-02)

- No changes to the integration.

## 1.1.0 (2026-11-01)

- No changes to the integration.

## 1.0.2 (2026-11-01)

- A new icon: original artwork of an electricity meter, in place of National Grid's artwork.

## 1.0.0 (2026-11-01)

Initial release.

- Near-real-time electric usage from National Grid (US) smart meters, in 15-minute steps, polled every 15 minutes.
- Everything the Energy dashboard's grid entry asks for: energy imported, energy exported, cost, export credit
  and a grid power sensor.
- Imports all the history National Grid still has for your meter on the first run.
- Real-time estimates are replaced with National Grid's settled meter data once a day, so past hours end up exact.
- Cost from your own bills (total charges ÷ kWh for each bill period), repriced when a new bill arrives.
- Handles the daylight saving time changes, National Grid outages and Home Assistant restarts without gaps
  or double counting.
- Setup in the UI, with re-authentication when your password changes.
