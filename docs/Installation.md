# Installation

**Needs:** Home Assistant 2026.11 or newer, a National Grid online account (the email and password you use on
National Grid's website, https://www.nationalgridus.com/), and an **electric smart meter**. Gas meters, and electric
meters without smart meter data, are skipped. Home Assistant must be able to reach National Grid over HTTPS:
`login.nationalgrid.com` (sign-in), `myaccount.nationalgrid.com` (accounts and usage) and
`gridapi-cm-prod-appgw.dpit.nationalgrid.com` (bill history).

## From the Marketplace

1. Press the **open this repository in the Marketplace** button in the [README](../README.md), or open
   **Settings → Marketplace**, search for **National Grid** and open it. If it isn't listed, add it as a custom
   repository from its address, `https://github.com/soullink9/HA-Marketplace-National-Grid`, category
   **Integration**.
2. Choose **Download**. The first install of an integration set up in the UI needs no restart.
3. Add it as described in [Adding the integration](#adding-the-integration).

## By hand

1. Download **nationalgrid.zip** from the
   [latest release](https://github.com/soullink9/HA-Marketplace-National-Grid/releases/latest), or copy the
   [`custom_components/nationalgrid`](../custom_components/nationalgrid) folder from this repository.
2. Put it in `/config/custom_components/`, so you end up with `/config/custom_components/nationalgrid/manifest.json`.
3. Restart Home Assistant.

Home Assistant installs the one library it needs, py-nationalgrid, by itself on the first start.

## Adding the integration

Go to **Settings → Devices & services → Add integration → National Grid**, and enter the email and password you use
on National Grid's website.

One entry covers every account linked to that login, and every electric smart meter on those accounts. Each meter
becomes a device named **National Grid** followed by its service point number. Adding the same login twice is
refused. Meters added to the login later appear by themselves within a day; a meter removed from it loses its device
(its statistics stay).

### The first start

The first start imports **all the history National Grid still has** for each meter, hour by hour, so it can take a
few minutes. Home Assistant shows the integration as loading until it's done. After that, it only fetches what's new.

If National Grid's settled data service is down at that moment, the integration starts with the last week of
real-time data and tries the full import again a few hours later.

Then set up the Energy dashboard: [Dashboards and Automations](Dashboards-and-Automations.md) shows what to pick
for each field.

## Coming from Opower

The Opower integration's National Grid support stopped working when National Grid changed its systems in early 2026.
To switch:

1. Remove the Opower entry (**Settings → Devices & services → Opower → ⋮ → Delete**). Its old statistics stay in
   the database.
2. Add National Grid as above.
3. In the Energy dashboard settings, **replace** the Opower statistics with this integration's. Don't list both, or
   the overlapping hours count twice.

Because this integration imports your full history, you don't lose past data by switching.

## Changing your password

When National Grid stops accepting the saved password, Home Assistant shows a **Reconfiguration required** notice.
Open it and enter the new password (the email stays the same). The integration doesn't keep retrying a rejected
password. To change the password before that happens, open **Settings → Devices & services → National Grid → ⋮ →
Reconfigure**.

## Updating

The Marketplace offers new releases under **Settings → Updates**. After updating, Home Assistant asks for a restart
(shown as a repair); the update takes effect then. By hand, replace the `nationalgrid` folder with the new version and
restart. The [changelog](../CHANGELOG.md) lists what changed. Your statistics and entities carry over. If a release
changes how past hours are stored, it re-imports your history once by itself after the update.

## Removing

1. **Settings → Devices & services → National Grid → ⋮ → Delete**.
2. Remove it in the Marketplace (or delete the `/config/custom_components/nationalgrid` folder) and restart.

The long-term statistics stay in Home Assistant's database, so the Energy dashboard keeps the history it already
showed. Remove them from the Energy dashboard settings if you no longer want them.
