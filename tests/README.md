# Tests

The tests run the integration inside a real Home Assistant, with the recorder, using
[pytest-homeassistant-custom-component](https://github.com/MatthewFlamm/pytest-homeassistant-custom-component),
against a fake National Grid. They need no network (the test package blocks it) and no account. From the
repository root:

```sh
scripts/install_checks.sh   # once
python -m pytest
```

`scripts/check.sh` runs them with ruff, mypy, a per-file coverage check and the zip build, as every workflow does.

| File | What it checks |
|---|---|
| `conftest.py` | Fixtures: custom integrations and the recorder on, the clock frozen in New York, the fake National Grid patched in, a config entry |
| `fake_national_grid.py` | The fake: answers like py-nationalgrid from a known true usage, with National Grid's delays and its daylight saving quirk |
| `fixtures/` | National Grid replies: a billing account with an electric and a gas meter, and three bills |
| `test_init.py` | Setup and unload, setup retried when National Grid is down, re-authentication when it refuses the password, unavailable sensors after a failed poll, meters added to and removed from the login, deleting a stale device |
| `test_config_flow.py` | The setup form, re-authentication and reconfiguration: success, every error, and a duplicate login |
| `test_sensor.py` | Every sensor's state, unit, name, icon and unique ID; an entity ID renamed in place |
| `test_diagnostics.py` | The diagnostics download, and that nothing in `TO_REDACT` survives |
| `test_translations.py` | No URL in any translation, every name and icon resolves, every field has a description, every error has text |
| `test_simulation.py` | Nine days of polls through the end of daylight saving time, outages, a restart and a new bill, every stored hour checked against the truth |
| `test_bad_data.py` | Bills, settled readings and real-time reads holding NaN, infinity, text or nothing never reach the statistics or sensors; errors are logged by type and status, never with their message |
| `test_quality_scale.py` | `quality_scale.yaml` lists every current quality scale rule, done or exempt with a reason; the manifest claims Platinum; the exemptions still hold; the typed config entry is used everywhere |
| `test_release.py` | The release scripts (against a fake Gitea server), the per-file coverage check, the workflows' rules (no telemetry, bash, pins, nothing from GitHub on Gitea), and that the minimum Home Assistant version agrees everywhere |

The tests currently run on Home Assistant 2026.10.4, the newest pytest-homeassistant-custom-component brings; try
changes on a real Home Assistant 2026.11 too.
