"""The setup form: asks for the National Grid website sign-in and checks it works.

When National Grid stops accepting the saved password, Home Assistant asks for the new one (re-authentication),
for the same login. Reconfigure (on the integration's page) lets the user enter the password again at any time,
also for the same login: a different login is a different entry, with its own meters.
"""

from collections.abc import Mapping
import logging
from typing import Any, override

from aiohttp import ClientError
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import TextSelector, TextSelectorConfig, TextSelectorType
from probatio import Required, Schema
from py_nationalgrid import (
    CannotConnectError,
    InvalidAuthError,
    NationalGridClient,
    NationalGridConfig,
    NationalGridError,
    create_cookie_jar,
)

from .const import DOMAIN, WEBSITE

_LOGGER = logging.getLogger(__name__)

EMAIL = TextSelector(TextSelectorConfig(type=TextSelectorType.EMAIL, autocomplete="username"))
PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD, autocomplete="current-password"))
USER_SCHEMA = Schema({Required(CONF_USERNAME): EMAIL, Required(CONF_PASSWORD): PASSWORD})
PASSWORD_SCHEMA = Schema({Required(CONF_PASSWORD): PASSWORD})


async def _sign_in_error(hass: HomeAssistant, data: dict[str, Any]) -> str | None:
    """Try signing in to National Grid. Returns None when it works, otherwise the form's error key."""
    # A session of its own (National Grid's sign-in needs its cookie jar), let go once the check is done.
    session = async_create_clientsession(hass, auto_cleanup=False, cookie_jar=create_cookie_jar())
    try:
        client = NationalGridClient(NationalGridConfig(**data), session=session)
        await client.get_linked_accounts()  # signs in; fails on a wrong email or password
    except InvalidAuthError:
        return "invalid_auth"
    except CannotConnectError, NationalGridError, ClientError, TimeoutError:
        return "cannot_connect"
    except Exception as err:  # noqa: BLE001 - shown on the form as "unexpected error" rather than a crash
        _LOGGER.debug("Unexpected error while signing in to National Grid: %s", type(err).__name__)
        return "unknown"
    finally:
        session.detach()  # Home Assistant's sessions are let go with detach(), never closed by integrations
    return None


class NationalGridConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a National Grid login (one entry per login; it covers every account linked to it)."""

    VERSION = 1
    MINOR_VERSION = 1

    @override
    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Show the form, then try to sign in with what was entered."""
        errors: dict[str, str] = {}
        if user_input:
            await self.async_set_unique_id(user_input[CONF_USERNAME].lower())
            self._abort_if_unique_id_configured()  # before signing in: no need to check a login that's already added
            if not (error := await _sign_in_error(self.hass, user_input)):
                return self.async_create_entry(title=user_input[CONF_USERNAME], data=user_input)
            errors["base"] = error
        return self.async_show_form(
            step_id="user",
            data_schema=self.add_suggested_values_to_schema(USER_SCHEMA, user_input),
            description_placeholders={"website": WEBSITE},
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: Mapping[str, Any]) -> ConfigFlowResult:
        """National Grid rejected the saved password: ask for the new one."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask only for the password, so the entry keeps its login (and its meters and statistics)."""
        return await self._password_step("reauth_confirm", self._get_reauth_entry(), user_input)

    async def async_step_reconfigure(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Enter the password again without waiting for National Grid to reject the old one."""
        return await self._password_step("reconfigure", self._get_reconfigure_entry(), user_input)

    async def _password_step(
        self, step_id: str, entry: ConfigEntry, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """The form reauth and reconfigure share: a new password for the entry's own login, checked first."""
        errors: dict[str, str] = {}
        if user_input:
            data = {CONF_USERNAME: entry.data[CONF_USERNAME], CONF_PASSWORD: user_input[CONF_PASSWORD]}
            if not (error := await _sign_in_error(self.hass, data)):
                return self.async_update_reload_and_abort(entry, data_updates=data)
            errors["base"] = error
        return self.async_show_form(
            step_id=step_id,
            data_schema=PASSWORD_SCHEMA,
            description_placeholders={"username": entry.data[CONF_USERNAME]},
            errors=errors,
        )
