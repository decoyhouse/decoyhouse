# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Taofeek
"""The stand-in agent: the tool calls and reply its plan gives for each message.

The plan maps a piece of the message, or "*" for any other, to
{"calls": [[tool, arguments], ...], "reply": "..."}, or to {"error": "..."}.
"""

import json
from pathlib import Path

from homeassistant.components import conversation
from homeassistant.const import MATCH_ALL
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import llm

PLAN = "standin_plan.json"


async def async_setup_entry(hass, entry, async_add_entities):
    async_add_entities([StandinAgent(entry)])


class StandinAgent(conversation.ConversationEntity, conversation.AbstractConversationAgent):
    _attr_has_entity_name = True
    _attr_name = None
    _attr_supported_features = conversation.ConversationEntityFeature.CONTROL

    def __init__(self, entry):
        self._attr_unique_id = entry.entry_id
        self._attr_device_info = dr.DeviceInfo(
            identifiers={("standin_agent", entry.entry_id)},
            name=entry.title,
            manufacturer="Stand-in",
            model="Stand-in model",
            model_id="standin-1",
            entry_type=dr.DeviceEntryType.SERVICE,
        )

    @property
    def supported_languages(self):
        return MATCH_ALL

    async def _async_handle_message(self, user_input, chat_log):
        await chat_log.async_provide_llm_data(
            user_input.as_llm_context("standin_agent"),
            [llm.LLM_API_ASSIST],
            None,
            user_input.extra_system_prompt,
        )
        path = Path(self.hass.config.path(PLAN))
        plan = await self.hass.async_add_executor_job(_read, path)
        step = next((v for k, v in plan.items() if k != "*" and k in user_input.text), None)
        step = step or plan.get("*") or {}
        if step.get("error"):
            raise HomeAssistantError(step["error"])
        for name, arguments in step.get("calls", []):
            content = conversation.AssistantContent(
                agent_id=self.entity_id,
                tool_calls=[llm.ToolInput(tool_name=name, tool_args=arguments)],
            )
            async for _ in chat_log.async_add_assistant_content(content):
                pass
        chat_log.async_add_assistant_content_without_tools(
            conversation.AssistantContent(agent_id=self.entity_id, content=step.get("reply", "OK."))
        )
        return conversation.async_get_result_from_chat_log(user_input, chat_log)


def _read(path):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
