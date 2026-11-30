# Disclosure

This project was primarily created for personal use and for my family. While I may provide updates, they are not guaranteed. However, if you've stumbled upon this and find it interesting, feel free to download and use it. I had a great time building this and hope you enjoy it.

Note: Built with the assistance of Claude.ai. I'm putting it here now so you don't have to hunt for it below.

<p align="center">
  <img src="docs/images/logo.png" alt="soullink9 logo" width="200">
</p>

# National Grid (NG)

Your National Grid (US) smart meter's electric usage and cost in Home Assistant, in 15-minute steps instead of days
behind, ready for the Energy dashboard. For National Grid customers with an electric smart meter, including those
who used the Opower integration's National Grid support, which stopped working when National Grid changed its
systems in early 2026.

[![Open your Home Assistant instance and open this repository in the Marketplace.](https://my.home-assistant.io/badges/marketplace_repository.svg)](https://my.home-assistant.io/redirect/marketplace_repository/?owner=soullink9&repository=HA-Marketplace-National-Grid&category=integration)

[![Open your Home Assistant instance and start setting up NG.](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=nationalgrid)

- **Near-real-time usage** from National Grid's 15-minute reads, checked every 15 minutes.
- **Everything the Energy dashboard's grid entry asks for:** energy imported, energy exported, cost, export credit
  and grid power.
- **Your whole history,** as far back as National Grid still has it, imported on the first start.
- **Exact numbers in the end:** estimates are swapped for National Grid's exact meter readings once they're
  published.
- **Cost from your own bills** (total charges ÷ kWh), so supply, delivery, taxes and fees are all included.
- **No gaps or double counting** through clock changes, outages and restarts.
- Setup and settings are done entirely in the UI, with no YAML, API keys or extra packages.

Each meter becomes a device named **National Grid** and its service point number, with four sensors for dashboards
and automations; the Energy dashboard reads the integration's long-term statistics. This is a hobby project, not
National Grid's: your bill is what counts, and the numbers here are a close guide to it.

## Install

**Needs:** Home Assistant 2026.11 or newer.

1. **Download.** Install from the Marketplace (**Settings → Marketplace**), or copy `custom_components/nationalgrid`
   into `/config/custom_components/` and restart.
2. **Add the integration.** Settings → Devices & services → Add integration → **National Grid**, and sign in with
   the email and password you use on National Grid's website. The first start imports your history, which can take a
   few minutes.
3. **Configure.** There's nothing to set: connect the Energy dashboard as
   [Dashboards and Automations](docs/Dashboards-and-Automations.md) shows.

## Documentation

The other pages here cover everything else:

| Page | What's in it |
|---|---|
| [Installation](docs/Installation.md) | What you need, installing from the Marketplace or by hand, signing in, coming from Opower, updating and removing |
| [Entities](docs/Entities.md) | Every sensor and long-term statistic, with its ID and unit |
| [Dashboards and Automations](docs/Dashboards-and-Automations.md) | Setting up the Energy dashboard, ready-made cards and an example automation |
| [How the Numbers Work](docs/How-the-Numbers-Work.md) | Real-time and settled data, the history import, daily corrections, and how cost is worked out |
| [Troubleshooting](docs/Troubleshooting.md) | Sign-in problems, missing meters or statistics, debug logging and known issues |
| [Privacy](docs/Privacy.md) | Every request it makes, what's stored, telemetry (none) and security |
| [Development](docs/Development.md) | The file layout, how an update works, testing and releasing |

## Privacy and Security

No extra account, API key or tracking: the integration talks only to National Grid (its sign-in service and its
customer APIs), sending your email and password to sign in and your account and meter numbers to fetch usage and
bills. Your email and password are stored in Home Assistant's own configuration storage like any other
integration's sign-in, and never appear in its logs or diagnostics. There is no telemetry of any kind, and the
repository's workflows turn off the GitHub CLI's usage reporting, which is on by default. See
[Privacy](docs/Privacy.md) and [SECURITY.md](SECURITY.md).

## Contributing

Bug reports and pull requests are welcome: [open an issue](https://github.com/soullink9/HA-Marketplace-National-Grid/issues/new/choose).
[Development](docs/Development.md) explains how the code works, and [CONTRIBUTING.md](CONTRIBUTING.md) how to check and
release a change.

## Credits

- **National Grid** provides the usage and billing data, from your own online account, under the terms of use of
  its website. The integration reaches it through the
  [py-nationalgrid](https://github.com/virtitnerd/py-nationalgrid) library (Apache-2.0), which Home Assistant
  installs by itself.

Not affiliated with or endorsed by National Grid, whose name is its trademark. The icon is original artwork made for
this project. Everything else was written for this project, with help from Claude, Anthropic's AI model.

## License

[MIT License](custom_components/nationalgrid/LICENSE). You may use, copy, change and share this integration freely,
as long as you keep the copyright notice. The usage and billing data it fetches stay under National Grid's terms.
