# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Taofeek
"""A stand-in for `claude -p --output-format stream-json`, for the runner's tests.

It prints the same kind of stream-json events as Claude Code and really calls
the decoy's MCP server, but it follows a plan instead of thinking. Only the
tests use it.

FAKE_CLAUDE_PLAN names a JSON file mapping each prompt (or "*") to
{"calls": [[tool, arguments], ...], "reply": text}, or to {"fail": message},
and may hold "servers": [[name, status], ...] to report in the init event.
FAKE_CLAUDE_LOG names a file that gets one JSON line per call.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import urllib.request
import uuid
from pathlib import Path

PREFIX = "mcp__home-assistant__"


def rpc(server: dict, method: str, params: dict) -> dict:
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    request = urllib.request.Request(
        server["url"],
        data=json.dumps(body).encode(),
        headers={
            **server.get("headers", {}),
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        },
        method="POST",
    )
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    with opener.open(request, timeout=60) as response:
        raw = response.read().decode()
    if not raw.lstrip().startswith("{"):
        raw = next(line[5:] for line in raw.splitlines() if line.startswith("data:"))
    return json.loads(raw)["result"]


def emit(event: dict) -> None:
    print(json.dumps(event), flush=True)


def main(argv: list[str]) -> int:
    if argv[:1] in (["--version"], ["-v"]):
        print("9.9.9 (Claude Code)")
        return 0
    parser = argparse.ArgumentParser(allow_abbrev=False)
    parser.add_argument("-p", "--print", dest="print_mode", action="store_true")
    parser.add_argument("prompt", nargs="?")
    parser.add_argument("--output-format")
    parser.add_argument("--verbose", action="store_true")
    parser.add_argument("--model")
    parser.add_argument("--permission-mode")
    parser.add_argument("--allowedTools")
    parser.add_argument("--mcp-config")
    parser.add_argument("--strict-mcp-config", action="store_true")
    parser.add_argument("--max-turns", type=int)
    parser.add_argument("--resume")
    args = parser.parse_args(argv)

    session = args.resume or str(uuid.uuid4())
    problems = []
    if not args.print_mode or args.output_format != "stream-json" or not args.verbose:
        problems.append("needs -p --output-format stream-json --verbose")
    if not args.strict_mcp_config or not args.mcp_config:
        problems.append("needs --strict-mcp-config and --mcp-config")
    if args.allowedTools != PREFIX + "*":
        problems.append(f"allowedTools is {args.allowedTools!r}")
    if os.environ.get("ENABLE_CLAUDEAI_MCP_SERVERS") != "false":
        problems.append("claude.ai connectors are on")
    if os.environ.get("CLAUDE_CODE_DISABLE_AUTO_MEMORY") != "1":
        problems.append("auto memory is on")

    plan_file = os.environ.get("FAKE_CLAUDE_PLAN")
    plan = json.loads(Path(plan_file).read_text(encoding="utf-8")) if plan_file else {}
    step = (
        plan.get(args.prompt)
        or plan.get("*")
        or {
            "calls": [["homeassistant__GetLiveContext", {}]],
            "reply": "All quiet at home.",
        }
    )
    upfront = os.environ.get("ENABLE_TOOL_SEARCH") == "false"
    log_file = os.environ.get("FAKE_CLAUDE_LOG")
    if log_file:
        with open(log_file, "a", encoding="utf-8") as handle:
            entry = {
                "prompt": args.prompt,
                "resume": args.resume,
                "session": session,
                "model": args.model,
                "mode": args.permission_mode,
                "max_turns": args.max_turns,
                "upfront": upfront,
                "cwd": os.getcwd(),
            }
            handle.write(json.dumps(entry) + "\n")

    if problems or "fail" in step:
        message = "; ".join(problems) or step["fail"]
        emit(
            {
                "type": "result",
                "subtype": "error_during_execution",
                "is_error": True,
                "result": message,
                "session_id": session,
            }
        )
        return 1

    config = json.loads(Path(args.mcp_config).read_text(encoding="utf-8"))
    server = config["mcpServers"]["home-assistant"]
    names = [tool["name"] for tool in rpc(server, "tools/list", {})["tools"]]
    servers = plan.get("servers") or [["home-assistant", "connected"]]
    emit(
        {
            "type": "system",
            "subtype": "init",
            "session_id": session,
            "cwd": os.getcwd(),
            "model": f"claude-{args.model}-fake",
            "permissionMode": args.permission_mode,
            "tools": ["Bash", "Read", "ToolSearch", *[PREFIX + name for name in names]],
            "mcp_servers": [{"name": name, "status": status} for name, status in servers],
        }
    )
    loaded: set[str] = set()
    for number, (tool, arguments) in enumerate(step.get("calls", [])):
        if not upfront and tool not in loaded:
            search = f"toolu_search_{number}"
            emit(
                {
                    "type": "assistant",
                    "session_id": session,
                    "parent_tool_use_id": None,
                    "message": {
                        "role": "assistant",
                        "content": [
                            {
                                "type": "tool_use",
                                "id": search,
                                "name": "ToolSearch",
                                "input": {"query": tool},
                            }
                        ],
                    },
                }
            )
            emit(
                {
                    "type": "user",
                    "session_id": session,
                    "parent_tool_use_id": None,
                    "message": {
                        "role": "user",
                        "content": [
                            {
                                "type": "tool_result",
                                "tool_use_id": search,
                                "content": [{"type": "tool_reference", "tool_name": PREFIX + tool}],
                            }
                        ],
                    },
                }
            )
            loaded.add(tool)
        use = f"toolu_{number}"
        emit(
            {
                "type": "assistant",
                "session_id": session,
                "parent_tool_use_id": None,
                "message": {
                    "role": "assistant",
                    "content": [
                        {"type": "tool_use", "id": use, "name": PREFIX + tool, "input": arguments}
                    ],
                },
            }
        )
        result = rpc(server, "tools/call", {"name": tool, "arguments": arguments})
        text = "\n".join(c.get("text", "") for c in result.get("content", []))
        emit(
            {
                "type": "user",
                "session_id": session,
                "parent_tool_use_id": None,
                "message": {
                    "role": "user",
                    "content": [
                        {
                            "type": "tool_result",
                            "tool_use_id": use,
                            "is_error": result.get("isError"),
                            "content": [{"type": "text", "text": text}],
                        }
                    ],
                },
            }
        )
    reply = step.get("reply", "Done.")
    emit(
        {
            "type": "assistant",
            "session_id": session,
            "parent_tool_use_id": None,
            "message": {"role": "assistant", "content": [{"type": "text", "text": reply}]},
        }
    )
    emit(
        {
            "type": "result",
            "subtype": "success",
            "is_error": False,
            "result": reply,
            "session_id": session,
            "num_turns": len(step.get("calls", [])) + 1,
            "total_cost_usd": 0.001,
            "duration_ms": 10,
            "permission_denials": [],
        }
    )
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
