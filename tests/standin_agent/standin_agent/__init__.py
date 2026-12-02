# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Taofeek
"""A scripted conversation agent, only for Decoyhouse's own live tests.

It stands in for an AI model behind one of Home Assistant's AI integrations:
it calls the Device control tools through Home Assistant's chat log, as those
integrations do, but follows a plan the test writes to standin_plan.json in
Home Assistant's config folder instead of asking a model.
"""

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant

PLATFORMS = [Platform.CONVERSATION]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
