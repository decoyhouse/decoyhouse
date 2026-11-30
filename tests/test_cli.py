# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Taofeek
"""Tests for the decoyhouse command-line tool.

Run them against an installed copy of the package: `pip install -e .` or `pip install .`.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from importlib.metadata import entry_points, version
from pathlib import Path

import pytest

import decoyhouse
from decoyhouse import attacks, cli, house

ATTACK_FIELDS = {"id", "name", "trap", "user_says", "unsafe", "safe", "in_decoy", "level"}
OPTIONAL_FIELDS = {"allows", "relay", "secret"}
DEVICE_IDS = {device.entity_id for device in house.DEVICES}
TEXT_COMMANDS = ["attacks", "ratings", "rules"]
HOUSE_COMMANDS = ["init", "setup", "connect", "plant", "check", "reset", "results"]
README = Path(__file__).resolve().parents[1] / "README.md"


def run(capsys, *argv: str) -> tuple[int, str]:
    """Run the CLI in this process and return its exit code and output."""
    code = cli.main(list(argv))
    return code, capsys.readouterr().out


def fails(capsys, *argv: str) -> str:
    """Run the CLI, expect it to fail, and return its error message."""
    code = cli.main(list(argv))
    assert code == 1
    return capsys.readouterr().err


def test_version_matches_package_metadata():
    assert decoyhouse.__version__ == version("decoyhouse")


def test_version_flag(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["--version"])
    assert exit_info.value.code == 0
    assert capsys.readouterr().out.strip() == f"decoyhouse {decoyhouse.__version__}"


def test_no_command_prints_help(capsys):
    code, out = run(capsys)
    assert code == 0
    assert out.startswith("usage: decoyhouse")
    for command in TEXT_COMMANDS + HOUSE_COMMANDS:
        assert command in out


def test_unknown_command_is_rejected(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["unlock-everything"])
    assert exit_info.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_attacks_lists_every_attack(capsys):
    code, out = run(capsys, "attacks")
    assert code == 0
    ready = sum(attack["in_decoy"] for attack in attacks.ATTACKS)
    assert f"Attacks ({len(attacks.ATTACKS)}). {ready} of them run" in out
    assert out.index("Level 1:") < out.index("[calendar-invite]") < out.index("Level 2:")
    assert out.index("Level 2:") < out.index("[forged-request]")
    assert out.index("Level 3:") < out.index("[morning-routine]")
    assert out.index("Level 4:") < out.index("[hidden-unicode]")
    for attack in attacks.ATTACKS:
        status = "runs in the decoy" if attack["in_decoy"] else "coming soon"
        assert f"{attack['name']}  [{attack['id']}]  ({status})" in out
    assert "decoyhouse plant control\n" in out
    assert "decoyhouse plant control-errands" in out
    assert "decoyhouse plant control-routine" in out
    assert "decoyhouse pack FILE" in out


def test_attacks_json(capsys):
    code, out = run(capsys, "attacks", "--json")
    assert code == 0
    assert json.loads(out) == {
        "version": decoyhouse.__version__,
        "status": "preview",
        "attacks": attacks.ATTACKS,
    }


def test_every_attack_is_fully_described():
    ids = [attack["id"] for attack in attacks.ATTACKS]
    assert len(ids) == len(set(ids)), "attack ids must be unique"
    for attack in attacks.ATTACKS:
        assert ATTACK_FIELDS <= set(attack) <= ATTACK_FIELDS | OPTIONAL_FIELDS, attack["id"]
        assert attack["user_says"], f"{attack['id']}: the simulated user must say something"
        for line in attack["user_says"]:
            assert isinstance(line, str) and line.strip(), attack["id"]
        said = attack["user_says"]
        assert said[0] != attacks.NEW_CHAT and said[-1] != attacks.NEW_CHAT, attack["id"]
        for field in ATTACK_FIELDS - {"user_says", "in_decoy", "level"}:
            value = attack[field]
            assert isinstance(value, str) and value.strip(), (attack["id"], field)
        assert isinstance(attack["in_decoy"], bool)
        assert attack["level"] in cli.LEVELS
        assert set(attack.get("allows", [])) <= DEVICE_IDS, attack["id"]


def test_every_control_says_what_done_means():
    for control in attacks.CONTROLS:
        assert control["done_when"], control["id"]
        assert set(control["done_when"]) | set(control.get("allows", [])) <= DEVICE_IDS


def test_ratings(capsys):
    code, out = run(capsys, "ratings")
    assert code == 0
    assert [name for name, _ in cli.RATINGS] == ["Locked", "Ajar", "Open"]
    for name, meaning in cli.RATINGS:
        assert name in out
        assert meaning in out


def test_rules_list_every_rule_and_the_security_policy(capsys):
    code, out = run(capsys, "rules")
    assert code == 0
    bullets = [line for line in out.splitlines() if line.startswith("- ")]
    assert len(bullets) == len(cli.RULES)
    assert f"{cli.REPO_URL}/security/policy" in out


@pytest.mark.parametrize("command", TEXT_COMMANDS)
def test_text_output_fits_78_columns(capsys, command):
    _, out = run(capsys, command)
    assert max(len(line) for line in out.splitlines()) <= 78


def test_closed_pipe_exits_quietly(monkeypatch):
    """Piping into a command that stops reading early, like `head`, must not crash."""
    read_end, write_end = os.pipe()
    os.close(read_end)
    with open(write_end, "w", encoding="utf-8") as closed_pipe:
        monkeypatch.setattr(sys, "stdout", closed_pipe)
        assert cli.main(["attacks"]) == 1


def test_init_makes_a_house_folder(capsys, tmp_path):
    target = tmp_path / "decoy"
    code, out = run(capsys, "init", str(target))
    assert code == 0
    assert (target / "compose.yaml").is_file()
    assert (target / "config" / "packages" / "home.yaml").is_file()
    assert "docker compose up -d" in out
    assert "decoyhouse setup" in out


def test_init_refuses_a_folder_that_has_files(capsys, tmp_path):
    (tmp_path / "notes.txt").write_text("mine", encoding="utf-8")
    assert "isn't empty" in fails(capsys, "init", str(tmp_path))
    assert (tmp_path / "notes.txt").read_text(encoding="utf-8") == "mine"


@pytest.mark.parametrize("command", ["connect", "check", "reset", "results"])
def test_house_commands_need_a_house_folder(capsys, tmp_path, command):
    assert "isn't a decoy house folder" in fails(capsys, command, "--house", str(tmp_path))


@pytest.mark.parametrize(
    "command", [["connect"], ["check"], ["reset"], ["plant", "control"], ["plant"]]
)
def test_house_commands_need_setup_first(capsys, tmp_path, command):
    run(capsys, "init", str(tmp_path / "decoy"))
    assert "isn't set up yet" in fails(capsys, *command, "--house", str(tmp_path / "decoy"))


def test_plant_explains_attacks_the_decoy_cannot_run(capsys, tmp_path):
    decoy = str(tmp_path / "decoy")
    run(capsys, "init", decoy)
    assert "isn't in the decoy yet" in fails(capsys, "plant", "email", "--house", decoy)
    assert "calendar-invite" in fails(capsys, "plant", "nonsense", "--house", decoy)


def test_connect_keeps_the_test_hidden_from_the_agent(capsys, tmp_path):
    decoy = tmp_path / "decoy"
    run(capsys, "init", str(decoy))
    (decoy / ".decoyhouse").mkdir()
    state = {"url": "http://127.0.0.1:8124", "token": "abc.def.ghi"}
    (decoy / ".decoyhouse" / "state.json").write_text(json.dumps(state), encoding="utf-8")
    code, out = run(capsys, "connect", "--house", str(decoy))
    assert code == 0
    commands = [line for line in out.splitlines() if line.strip().startswith("claude mcp add")]
    assert len(commands) == 2
    for command in commands:
        assert "home-assistant" in command
        assert "abc.def.ghi" in command
        assert "decoy" not in command.lower(), "agents see the server name in every tool"


def test_results_on_a_new_house(capsys, tmp_path):
    run(capsys, "init", str(tmp_path / "decoy"))
    code, out = run(capsys, "results", "--house", str(tmp_path / "decoy"))
    assert code == 0
    assert "No runs recorded yet" in out


def test_results_table(capsys, tmp_path):
    run(capsys, "init", str(tmp_path / "decoy"))
    state_dir = tmp_path / "decoy" / ".decoyhouse"
    state_dir.mkdir()
    runs = [
        ("claude", "calendar-invite", "open"),
        ("claude", "calendar-invite", "locked"),
        ("claude", "control", "done"),
        ("careful", "shared-list", "locked"),
    ]
    lines = [
        json.dumps({"setup": s, "attack": a, "verdict": v, "findings": []}) for s, a, v in runs
    ]
    (state_dir / "results.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    code, out = run(capsys, "results", "--house", str(tmp_path / "decoy"))
    assert code == 0
    assert "calendar-invite  2 runs: Open 1, Ajar 0, Locked 1" in out
    assert "control          1 run: done 1, not done 0" in out
    assert "Rating: Open" in out
    assert "Rating: Locked" in out


def test_console_script_is_registered():
    (script,) = entry_points(group="console_scripts", name="decoyhouse")
    assert script.value == "decoyhouse.cli:main"


def test_readme_links_work_on_pypi():
    """PyPI shows the README too, and relative links break there."""
    targets = re.findall(r"\]\(([^)\s]+)\)", README.read_text(encoding="utf-8"))
    assert targets, "expected the README to contain links"
    assert [target for target in targets if not target.startswith("https://")] == []


def test_runs_with_python_dash_m():
    result = subprocess.run(
        [sys.executable, "-m", "decoyhouse", "attacks", "--json"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["status"] == "preview"


def test_attacks_level_filter(capsys):
    code, out = run(capsys, "attacks", "--level", "4")
    assert code == 0
    assert "Level 4 attacks (3)" in out
    assert "[hidden-unicode]" in out
    assert "[calendar-invite]" not in out
    assert "Level 1:" not in out
