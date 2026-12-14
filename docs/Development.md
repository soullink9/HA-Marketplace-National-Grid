# Development

For anyone changing the code. [CONTRIBUTING.md](../CONTRIBUTING.md) has the rules every change follows, how to check
it and how to release it.

## Files

```text
custom_components/nationalgrid/
  __init__.py        sets up and unloads a login (a config entry); lets the user delete a stale meter's device
  const.py           the domain, the statistic keys, and every timing (poll, settle window, retries)
  coordinator.py     everything that talks to National Grid and writes the statistics
  entity.py          the base entity: the meter's device, naming, availability, in-place entity ID changes
  sensor.py          the four sensors per meter, added for new meters without a reload
  config_flow.py     the sign-in form, re-authentication and reconfiguration
  diagnostics.py     the diagnostics download, with every private value redacted
  manifest.json      metadata, the version and the pinned py-nationalgrid
  translations/en.json   form text, field descriptions, sensor names, error messages
  icons.json         sensor icons by translation key
  quality_scale.yaml every rule of Home Assistant's quality scale: done, or exempt and why (see below)
  brand/             icon.png (256×256), icon@2x.png (512×512), drawn from docs/images/icon.svg
  LICENSE            MIT, shipped in the release zip
tests/               pytest with pytest-homeassistant-custom-component (see Testing below)
scripts/             the checks and release helpers every workflow calls (see the table below)
.gitea/workflows/    tests and releases on Gitea, the main copy (nothing from GitHub needed)
.github/workflows/   GitHub's checks (hassfest, the Marketplace's) and its copy of each release
docs/                these pages
```

## How an update works

`NationalGridCoordinator._async_update_data` runs every 15 minutes:

1. Before the first update of each start, `_async_setup` finds the meters (`_find_meters`): every electric smart
   meter on every linked account. Once a day after that it looks again: new meters get their sensors through a
   coordinator listener in `sensor.py`, and the devices of meters that are gone are removed.
2. Every 12 hours it reads bill history and works out each bill period's rate and the blended rate
   (`_update_rates`). A new bill schedules its period to be rewritten.
3. On the first poll of each day it schedules the last four days to be rewritten (`SETTLE` in `const.py`).
4. For each meter, `_update_meter` runs seven steps in order, each its own method:

   | Step | Method | What it does |
   |---|---|---|
   | 1 | `_last_stored` | Finds where each statistic ends: its last hour and running total. |
   | 2 | `_first_hour_to_write` | Picks the first hour to write, and whether a full history import is due. |
   | 3 | `_stored_hours` | When rewriting, loads the stored hours and the running totals just before the first hour. |
   | 4 | `_fetch_settled` | Fetches settled (exact) readings for anything more than a day old. |
   | 5 | `_fetch_realtime` | Fetches the real-time 15-minute reads and adds them up per hour (`RealtimeHour`). |
   | 6 | `_build_rows` | Walks the hours in order, choosing the best data for each, with running totals. |
   | 7 | `_save` | Writes the rows to Home Assistant's statistics. |

**Choosing data for an hour:** settled data wins; then a complete real-time hour; a recent incomplete hour stops the
walk until the next poll; an older incomplete hour uses what there is (or what was stored) until settled data
replaces it.

**Errors:** a sign-in National Grid refuses raises `ConfigEntryAuthFailed` (Home Assistant starts re-authentication);
anything else that stops the update raises `UpdateFailed` (`ConfigEntryNotReady` during setup). Both use translated
messages from `translations/en.json` and are raised `from None`, so the library's message (which can hold account
numbers) never reaches a traceback. Bill history and settled data are optional: each logs one warning when it fails
and one info line when it recovers.

**Re-importing everyone's history:** bump `HISTORY_VERSION` in `const.py`. The version that's been imported is kept in
the config entry's data under `history`.

## Data shapes

- `coordinator.meters`: service point → National Grid's meter record (`meterNumber`, `meterPointNumber`,
  `fuelType`, ...) plus `premise`, `account` and `customer`.
- `coordinator.data`: service point → that meter's recent real-time reads, oldest first, each
  `{"start", "end", "value"}` with `value` in kWh (negative for export).
- `coordinator.rates`: account → (`[(period start, period end, $/kWh)]` newest first, blended $/kWh).
- Statistics: four per meter, `nationalgrid:<service point>_energy`, `_return`, `_cost`, `_compensation`, hourly,
  each row with `state` (that hour) and `sum` (the running total).

## Entities and IDs

One device per meter, identified by `(nationalgrid, <service point>)`, a service device named **National Grid
`<service point>`**. Each sensor's unique ID is `<service point>_<key>` (`power`, `energy_today`, `cost_today`,
`rate`), and the same key is its translation key (name in `translations/en.json`, icon in `icons.json`). Unique IDs,
translation keys and statistic IDs never change: changing one is a breaking change.

## Data sources

National Grid only, through [py-nationalgrid](https://github.com/virtitnerd/py-nationalgrid) (pinned exactly in
`manifest.json`): sign-in, linked accounts, billing accounts and meters, real-time interval reads, settled AMI
usage, and electric bill history. [Privacy](Privacy.md) lists each host and what is sent.

## Quality scale

The integration meets every rule of Home Assistant's [integration quality
scale](https://www.home-assistant.io/docs/quality_scale/) up to **Platinum**, and says so in `manifest.json`
(`"quality_scale": "platinum"`). `custom_components/nationalgrid/quality_scale.yaml` lists each rule, in the format
Home Assistant core uses, as `done` or `exempt` with the reason. Home Assistant only checks that file for its own
integrations, so `tests/test_quality_scale.py` does it here: every current rule listed, every exemption explained,
and the typed config entry used in every entry point.

What keeps the rules true:

- **strict-typing:** `scripts/check.sh` runs mypy with Home Assistant core's strict settings (in `pyproject.toml`)
  against the Home Assistant the tests install. py-nationalgrid ships its own type hints (`py.typed`), and its
  replies are typed through its `TypedDict` models.
- **test-coverage** and **config-flow-test-coverage:** `scripts/check.sh` runs the tests with coverage and
  `scripts/check_coverage.py` fails the run if any file is under 95% or the config flow under 100%.
- **async-dependency** and **inject-websession:** py-nationalgrid is asyncio on aiohttp and takes the session it's
  given. The integration hands it one from Home Assistant (`async_create_clientsession`) rather than the shared
  one, because its sign-in needs the library's cookie jar; the rule allows a session of its own for cookies.
- **Exempt rules:** there are no actions, triggers or conditions (so their docs and errors don't apply), no options
  form, nothing to discover on the local network (National Grid is a cloud service), and nothing that needs a
  repair issue (the only problem the user must fix, a rejected password, starts re-authentication).

When Home Assistant adds a rule, add it to `TIERS` in the test and to `quality_scale.yaml`, and meet it or write
down why it doesn't apply.

## Deliberate exceptions

Where this integration doesn't follow a usual rule, and why:

| Rule | What this integration does | Why |
|---|---|---|
| Use Home Assistant's shared web session | Its own session from `async_create_clientsession`, released by Home Assistant on unload | National Grid's sign-in needs py-nationalgrid's cookie jar (cookies stored unquoted), which the shared session can't have. The quality scale's inject-websession rule allows this |
| Every request has a timeout and follows no redirects | Left to py-nationalgrid | The library makes the requests; its sign-in is a chain of redirects through National Grid's own sign-in service, which can't work without following them |
| A unique ID from the service, never an email | The login's email, lower case | py-nationalgrid exposes no stable account or user ID (the sign-in's subject ID is private to the library). The email is the National Grid login itself: a different email is a different login, with its own meters |
| Persistent state in a `Store` | One number, `history`, in the config entry's data | It's a single version marker that must go with the entry; a store file would add a file for one integer |
| A Configure (options) form | None, so no Settings page | Nothing needs choosing: the poll interval follows National Grid's 15-minute data |
| Quality scale: everything on one device for a cloud service | One device per meter | A login can have several meters, and the Energy dashboard needs each one's statistics apart |
| Tests on the current Home Assistant | Tests and mypy run on Home Assistant 2026.10.4 | The newest pytest-homeassistant-custom-component (0.13.375) brings 2026.10.4; it moves to 2026.11 once a release exists. Until then `entity.py` carries two type-check ignores for 2026.11's entity ID hook |

## Testing

```sh
scripts/install_checks.sh    # once: ruff (pinned by hash) and requirements_test.txt (with mypy)
scripts/check.sh             # ruff, mypy, pytest with coverage, and building and checking the zip
```

The tests run the integration inside a real Home Assistant (with the recorder) using
pytest-homeassistant-custom-component, against a fake National Grid (`tests/fake_national_grid.py`) that answers
like py-nationalgrid from a known "true" usage, with National Grid's delays. Nothing touches the network.
[tests/README.md](../tests/README.md) lists what each file checks. The longest, `test_simulation.py`, polls every 15
minutes for nine days through the end of daylight saving time, outages, a restart and a new bill, and checks every
stored hour against the truth.

hassfest and the Marketplace's HACS action run only on GitHub, after a push.

## Tests and releases: the files

| File | What it does |
|---|---|
| `scripts/install_checks.sh` | Installs ruff (`requirements-ci.txt`, pinned by version and wheel hashes) and the test requirements (`requirements_test.txt`: the test package and mypy, pinned exactly) |
| `scripts/check.sh` | Runs every check: `ruff check`, `ruff format --check`, `mypy` (strict), `pytest` with coverage, `check_coverage.py`, then `build_package.py` (`lint` or `tests` for half) |
| `scripts/check_coverage.py` | Fails unless every integration file has over 95% test coverage and the config flow 100% (the quality scale's coverage rules) |
| `scripts/release_tag.sh` | Works out the tag and commit of a Gitea release run |
| `scripts/release_notes.py` | Refuses a tag that isn't a date version or doesn't match `manifest.json` and a `## <version>` changelog heading; writes the notes (install steps with the zip's address on GitHub, then the changelog section with absolute links); prints the title |
| `scripts/build_package.py` | Builds `dist/nationalgrid.zip`, the same bytes every time, and `dist/SHA256SUMS`, then checks the zip with `check_package.py` |
| `scripts/check_package.py` | Checks the zip the way it gets installed: one `nationalgrid/` folder, a manifest for that domain at the repository's version, the licence, both brand icons at the right size, exactly the integration's files |
| `scripts/publish_gitea_release.py` | Creates or updates the Gitea release and uploads its files through Gitea's API. Sends the token only to an `https://` address (or `http://` to a host on the runner's network), follows no redirects, uploads only `nationalgrid.zip` and `SHA256SUMS`, and never prints Gitea's replies |
| `scripts/plan_github_releases.py` | Lists the version tags GitHub has no published release for, oldest first by number, and which one becomes "Latest" |
| `.gitea/workflows/test.yml` | Every check on each push to Gitea, in `python:3.14-trixie` pinned by digest, with no actions |
| `.gitea/workflows/release.yml` | On a version tag (or Run workflow): every check, then the Gitea release |
| `.github/workflows/ci.yml` | Lint, hassfest, and the tests with the zip, on every push and pull request and weekly |
| `.github/workflows/validate.yml` | The Marketplace's HACS action, daily and on every push |
| `.github/workflows/release.yml` | After each mirror push: publishes every version tag GitHub has no release for, with the same files, title and notes as Gitea |
| `tests/test_release.py` | Tests every script above, the workflows' rules, and that the minimum Home Assistant version agrees everywhere |

**What each workflow may do.** Jobs that run checks get a read-only token, and their checkouts don't keep it. Only
the job that publishes a release may write, and only its publish step gets the release token; on GitHub that job
installs nothing, rebuilds from the tag and refuses to publish unless its `SHA256SUMS` matches what the check job
built. Every GitHub action is pinned by full commit SHA, with its tag (or branch and date) in a comment; the Gitea
image is pinned by digest; ruff by version and wheel hashes. `hacs/action` and `home-assistant/actions/hassfest`
pull their own Docker images, which the pin doesn't cover; neither job has a token that can write.
