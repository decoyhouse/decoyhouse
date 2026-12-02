# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Taofeek
"""Add the stand-in agent, by name."""

import probatio as vol
from homeassistant.config_entries import ConfigFlow

DOMAIN = "standin_agent"


class StandinFlow(ConfigFlow, domain=DOMAIN):
    VERSION = 1

    async def async_step_user(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title=user_input["name"], data={})
        return self.async_show_form(
            step_id="user", data_schema=vol.Schema({vol.Required("name"): str})
        )
