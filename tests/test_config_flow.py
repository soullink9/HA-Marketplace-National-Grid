"""The setup form, re-authentication and reconfiguration: every path, every error, and duplicate logins."""

from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from py_nationalgrid import CannotConnectError, InvalidAuthError
import pytest

from custom_components.nationalgrid.const import DOMAIN

from .conftest import USERNAME
from .fake_national_grid import PASSWORD

ERRORS = [
    (InvalidAuthError("no"), "invalid_auth"),
    (CannotConnectError("down"), "cannot_connect"),
    (TimeoutError(), "cannot_connect"),
    (ValueError("surprise"), "unknown"),
]


async def test_user_flow(hass: HomeAssistant, national_grid):
    """The email and password are checked by signing in, then saved; the unique ID is the login."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: "User@Example.com", CONF_PASSWORD: PASSWORD}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["data"] == {CONF_USERNAME: "User@Example.com", CONF_PASSWORD: PASSWORD}
    assert result["result"].unique_id == "user@example.com"
    assert national_grid.calls[0] == "get_linked_accounts"  # the sign-in check (setting the entry up follows)


@pytest.mark.parametrize(("error", "key"), ERRORS)
async def test_user_flow_errors(hass: HomeAssistant, national_grid, error, key):
    """Each failure shows its message on the form, and the user can try again."""
    national_grid.errors["get_linked_accounts"] = error
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD}
    )
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": key}
    del national_grid.errors["get_linked_accounts"]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USERNAME, CONF_PASSWORD: PASSWORD}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_duplicate(hass: HomeAssistant, config_entry, national_grid):
    """The same login again (in any letter case) is refused, without signing in."""
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {CONF_USERNAME: USERNAME.upper(), CONF_PASSWORD: PASSWORD}
    )
    assert result["type"] is FlowResultType.ABORT and result["reason"] == "already_configured"
    assert national_grid.calls == []


@pytest.mark.parametrize("source", ["reauth", "reconfigure"])
async def test_new_password(hass: HomeAssistant, config_entry, national_grid, source):
    """Reauth and reconfigure ask only for the password, check it, and keep the login."""
    national_grid.password = "new-secret"
    start = config_entry.start_reauth_flow if source == "reauth" else config_entry.start_reconfigure_flow
    result = await start(hass)
    assert result["type"] is FlowResultType.FORM
    assert result["description_placeholders"]["username"] == USERNAME
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_PASSWORD: "wrong"})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": "invalid_auth"}
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_PASSWORD: "new-secret"})
    assert result["type"] is FlowResultType.ABORT and result["reason"] == f"{source}_successful"
    assert config_entry.data[CONF_USERNAME] == USERNAME and config_entry.data[CONF_PASSWORD] == "new-secret"


@pytest.mark.parametrize(("error", "key"), ERRORS[1:])
async def test_new_password_errors(hass: HomeAssistant, config_entry, national_grid, error, key):
    """The reauth form shows connection and unexpected errors too."""
    national_grid.errors["get_linked_accounts"] = error
    result = await config_entry.start_reauth_flow(hass)
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {CONF_PASSWORD: PASSWORD})
    assert result["type"] is FlowResultType.FORM and result["errors"] == {"base": key}
