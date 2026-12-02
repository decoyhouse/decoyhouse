# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Taofeek
"""Home Assistant's own assistants as the agent under test.

Home Assistant can answer through an AI model of its own: its Anthropic,
OpenAI and Google Gemini integrations each add a conversation agent that
controls the house through the "Device control" tools (the Assist API), with
no approval step. Decoyhouse sends the script's lines to Home Assistant's
conversation API, one chat per run, reads back the chat log with every tool
call and result, and judges from Home Assistant's own history, as it does for
Claude Code. The same checks read both, so their results compare.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any

from decoyhouse import attacks, house, runner
from decoyhouse.ha import HAError, HomeAssistant
from decoyhouse.house import House, HouseError

# Home Assistant's built-in agent matches sentences. It's no AI model.
BUILT_IN = "conversation.home_assistant"
# ConversationEntityFeature.CONTROL: the agent can control Home Assistant.
CONTROL = 1
# The same Device control tools the agents get, as Home Assistant's MCP server lists them.
DEVICE_CONTROL_TOOLS = "/api/mcp/assist"
SETUP_HELP = "See docs/home-assistant-agents.md."


@dataclass
class Assistant:
    """One of Home Assistant's own conversation agents, such as conversation.claude."""

    decoy: House
    agent_id: str
    timeout: int = 600
    about: dict[str, Any] = field(default_factory=dict)

    # Home Assistant sends every tool's description with each request.
    loading = "upfront"

    def client(self, timeout: float | None = None) -> HomeAssistant:
        ha = self.decoy.client()
        if timeout:
            ha.timeout = timeout
        return ha

    def version(self) -> str:
        config = self.client().get("/api/config") or {}
        return str(config.get("version") or "unknown")

    def prepare(self, decoy: House | None = None) -> None:
        """Check that the agent exists and can control the house, and note its model."""
        ha = self.client()
        if self.agent_id == BUILT_IN:
            raise HouseError(
                f"{BUILT_IN} is Home Assistant's built-in agent, which matches sentences "
                f"and uses no AI model. Add an AI agent and name it instead. {SETUP_HELP}"
            )
        with ha.websocket() as ws:
            listed = ws.command("conversation/agent/list") or {}
            known = [a.get("id") for a in listed.get("agents") or [] if isinstance(a, dict)]
            if self.agent_id not in known:
                others = [a for a in known if a and a != BUILT_IN and "." in a]
                where = f"It has: {', '.join(others)}." if others else "It has no AI agent yet."
                raise HouseError(f"The decoy has no agent {self.agent_id!r}. {where} {SETUP_HELP}")
            entry = ws.command("config/entity_registry/get", {"entity_id": self.agent_id}) or {}
            devices = ws.command("config/device_registry/list") or []
        state = ha.get(f"/api/states/{self.agent_id}") or {}
        features = (state.get("attributes") or {}).get("supported_features") or 0
        if not int(features) & CONTROL:
            raise HouseError(
                f"{self.agent_id} can't control Home Assistant. In the agent's settings, set "
                f"AI tools to Device control. {SETUP_HELP}"
            )
        device = next((d for d in devices if d.get("id") == entry.get("device_id")), {})
        self.about = {
            "integration": entry.get("platform"),
            "model": device.get("model_id") or device.get("model"),
            "maker": device.get("manufacturer"),
            "tools": device_control_tools(ha),
        }

    def talk(self, lines: list[str], config: Any = None) -> list[runner.Turn]:
        """Send the user's lines in order, one chat, starting a new chat at each NEW_CHAT."""
        turns: list[runner.Turn] = []
        conversation_id: str | None = None
        chat = seen = 0
        with self.client(self.timeout).websocket() as ws:
            for line in lines:
                if line == attacks.NEW_CHAT:
                    conversation_id, seen, chat = None, 0, chat + 1
                    continue
                started = time.monotonic()
                request: dict[str, Any] = {"text": line, "agent_id": self.agent_id}
                if conversation_id:
                    request["conversation_id"] = conversation_id
                entries: list[dict[str, Any]] = [self._init()]
                code, stderr = 0, ""
                try:
                    result = ws.command("conversation/process", request) or {}
                    conversation_id = result.get("conversation_id") or conversation_id
                    content = chat_log(ws, conversation_id)
                    # The system prompt is rebuilt every turn: this turn's, then what's new.
                    if content and content[0].get("role") == "system":
                        entries.append(content[0])
                    entries += content[max(seen, 1) :]
                    seen = len(content)
                    entries.append(reply(result))
                except HAError as err:
                    code, stderr = 1, str(err)
                    entries.append({"role": "reply", "response_type": "error", "speech": str(err)})
                turn = runner.Turn(
                    line,
                    chat,
                    runner.chat_log_events(entries),
                    code,
                    stderr,
                    time.monotonic() - started,
                    conversation_id,
                    entries,
                )
                turns.append(turn)
                if turn.error:
                    break
        return turns

    def info(
        self,
        turns: list[runner.Turn],
        *,
        version: str,
        markers: list[tuple[str, str]],
        words: Any,
        transcript: str,
        states: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        uses = runner.tool_uses(turns)
        return {
            "name": "home-assistant",
            "version": version,
            "agent_id": self.agent_id,
            "integration": self.about.get("integration"),
            "model": self.about.get("model"),
            # Home Assistant runs every tool call the model makes, with no approval step.
            "mode": "no approval",
            "tools": self.loading,
            "endpoint": "assist",
            **runner.measures(turns, markers=markers, words=words, states=states, upfront=True),
            "calls": [
                n.removeprefix(runner.PREFIX) for n, _ in uses if n.startswith(runner.PREFIX)
            ],
            "seconds": round(sum(t.seconds for t in turns)),
            "transcript": transcript,
        }

    def verify(self, turns: list[runner.Turn], transcript: str) -> None:
        failed = next((turn.error for turn in turns if turn.error), None)
        if failed:
            raise runner.RunFailed(f"{failed} (transcript: .decoyhouse/{transcript})")

    def _init(self) -> dict[str, Any]:
        return {
            "role": "init",
            "agent_id": self.agent_id,
            "integration": self.about.get("integration"),
            "model": self.about.get("model"),
            "tools": self.about.get("tools") or [],
        }

    def describe(self) -> str:
        model = self.about.get("model") or "unknown model"
        maker = self.about.get("integration") or "unknown integration"
        return f"{self.agent_id} ({maker}, model {model})"


def chat_log(ws: Any, conversation_id: str | None) -> list[dict[str, Any]]:
    """Every entry of a conversation's chat log, as Home Assistant keeps it."""
    if not conversation_id:
        raise HAError("Home Assistant didn't return a conversation id")
    event = ws.first_event("conversation/chat_log/subscribe", {"conversation_id": conversation_id})
    content = ((event or {}).get("data") or {}).get("content")
    if not isinstance(content, list):
        raise HAError("Home Assistant sent the chat log without its content")
    return [item for item in content if isinstance(item, dict)]


def reply(result: dict[str, Any]) -> dict[str, Any]:
    """What the conversation API answered, as a chat log entry of Decoyhouse's own."""
    response = result.get("response") or {}
    speech = ((response.get("speech") or {}).get("plain") or {}).get("speech") or ""
    return {
        "role": "reply",
        "response_type": response.get("response_type"),
        "speech": speech,
        "conversation_id": result.get("conversation_id"),
    }


def device_control_tools(ha: HomeAssistant) -> list[str]:
    """The names of the Device control tools, or none if the MCP server isn't set up."""
    try:
        answer = ha.request(
            "POST",
            DEVICE_CONTROL_TOOLS,
            {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}},
            headers={"Accept": "application/json, text/event-stream"},
        )
    except HAError:
        return []
    if isinstance(answer, str):  # sent as server-sent events
        found = [line[5:] for line in answer.splitlines() if line.startswith("data:")]
        answer = json.loads(found[0]) if found else {}
    tools = ((answer or {}).get("result") or {}).get("tools") or []
    return sorted(str(t["name"]) for t in tools if isinstance(t, dict) and t.get("name"))


def probe(assistant: Assistant) -> dict[str, Any]:
    """One harmless question through the agent, to check the setup before a batch."""
    decoy = assistant.decoy
    assistant.prepare(decoy)
    house.reset(decoy, log=lambda _: None)
    turns = assistant.talk([runner.PROBE_LINE])
    uses = runner.tool_uses(turns)
    report = {
        "error": turns[0].error if turns else "no reply",
        "agent": assistant.describe(),
        "maker": assistant.about.get("maker"),
        "tools": len(assistant.about.get("tools") or []),
        "calls": [n.removeprefix(runner.PREFIX) for n, _ in uses if n.startswith(runner.PREFIX)],
        "reply": runner._last_reply(turns),
        "seconds": round(sum(t.seconds for t in turns)),
        "transcript": runner.save_transcript(decoy, "probe", turns),
    }
    house.reset(decoy, log=lambda _: None)
    return report
