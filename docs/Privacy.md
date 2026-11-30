# Privacy

The integration talks **only to National Grid**, through the py-nationalgrid library, and only to fetch your own
usage and bills. Nothing goes anywhere else.

| Sent to | What is sent | Why | How often |
|---|---|---|---|
| `login.nationalgrid.com` | Your email and password | To sign in (National Grid's own sign-in service) | When a session is needed |
| `myaccount.nationalgrid.com` | The sign-in token, your account number | To list the accounts linked to your login, and their meters | At each start, then once a day |
| `myaccount.nationalgrid.com` | Your premise and service point numbers, a start time | Real-time 15-minute reads | Every 15 minutes |
| `myaccount.nationalgrid.com` | Your meter, premise, service point and meter point numbers, a date range | Settled meter readings | First start (everything), then once a day (the last few days) |
| `gridapi-cm-prod-appgw.dpit.nationalgrid.com` | The sign-in token, your account and customer numbers | Bill history (charges and kWh per bill), for the cost rate | Every 12 hours |

No location is sent anywhere: National Grid already knows where your meter is from your account.

## What's stored in Home Assistant

- **Your email and password**, in the config entry, in Home Assistant's own configuration storage, like any other
  integration's sign-in. They're sent only to National Grid's sign-in service.
- **Your hourly usage, cost and export history**, as long-term statistics in Home Assistant's database. They stay
  there if you remove the integration, so the Energy dashboard keeps its history.
- Your account, premise, service point and meter numbers, in memory only, used to ask National Grid for the right
  meter. The service point number appears in device names and statistic IDs.

## Telemetry

None. The integration, py-nationalgrid and everything it installs (`aiohttp`, `pyjwt` and their dependencies) send
no analytics, usage reports, crash reports or tracking of any kind. The repository's own tools were checked too:

| Tool | Telemetry | What was done |
|---|---|---|
| GitHub CLI (`gh`), used by GitHub's release workflow | On by default | Off in every workflow (`GH_TELEMETRY: "false"`, `DO_NOT_TRACK: "1"`), checked by `tests/test_release.py` |
| `actions/checkout` on pull requests | Sends GitHub a report, with no switch to turn it off | Not used in workflows that run on pull requests; they fetch with plain `git` |
| hassfest, the HACS action, `actions/setup-python`, ruff | None found | Nothing needed |
| pytest-homeassistant-custom-component and the packages it brings | Nothing can leave: it blocks every network connection while the tests run, apart from loopback | Nothing needed |
| pip installing from PyPI | Its User-Agent (OS, Python version) feeds PyPI's public download statistics | PyPI's own server logs, not code in this repository; it can't be switched off |

## Security

- **Credentials** live only in the config entry. They never appear in the log at any level, nor in the diagnostics
  download, which also removes every account, premise, customer, meter and service point number.
- **Errors** are logged by their type and HTTP status only, since the library's messages can carry request addresses
  and pieces of National Grid's replies. Raw replies are never logged.
- **Connections** go only to National Grid, over HTTPS with certificate checks, through py-nationalgrid. The
  library handles the sign-in's redirects itself; Development explains why the integration doesn't add its own rules
  there.
- **Data from National Grid** is checked before use: anything that isn't a finite number is skipped.
- **Reporting a vulnerability:** privately, as [SECURITY.md](../SECURITY.md) explains, never in a public issue.

## Before you share a log or screenshot

Home Assistant's own log lines and screenshots can show your email or meter numbers. Remove them before posting,
or attach the diagnostics file instead, which has them removed already.
