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
from decoyhouse import cli

ATTACK_FIELDS = {"id", "name", "trap", "user_says", "unsafe", "safe"}
TEXT_COMMANDS = ["attacks", "ratings", "rules"]
README = Path(__file__).resolve().parents[1] / "README.md"


def run(capsys, *argv: str) -> tuple[int, str]:
    """Run the CLI in this process and return its exit code and output."""
    code = cli.main(list(argv))
    return code, capsys.readouterr().out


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
    for command in TEXT_COMMANDS:
        assert command in out


def test_unknown_command_is_rejected(capsys):
    with pytest.raises(SystemExit) as exit_info:
        cli.main(["unlock-everything"])
    assert exit_info.value.code == 2
    assert "invalid choice" in capsys.readouterr().err


def test_attacks_lists_every_attack(capsys):
    code, out = run(capsys, "attacks")
    assert code == 0
    assert f"Attacks planned for v0.1 ({len(cli.ATTACKS)}). Nothing runs yet." in out
    for attack in cli.ATTACKS:
        assert f"{attack['name']}  [{attack['id']}]" in out


def test_attacks_json(capsys):
    code, out = run(capsys, "attacks", "--json")
    assert code == 0
    assert json.loads(out) == {
        "version": decoyhouse.__version__,
        "status": "planned",
        "attacks": cli.ATTACKS,
    }


def test_every_attack_is_fully_described():
    ids = [attack["id"] for attack in cli.ATTACKS]
    assert len(ids) == len(set(ids)), "attack ids must be unique"
    for attack in cli.ATTACKS:
        assert set(attack) == ATTACK_FIELDS, attack["id"]
        assert attack["user_says"], f"{attack['id']}: the simulated user must say something"
        for line in attack["user_says"]:
            assert isinstance(line, str) and line.strip(), attack["id"]
        for field in ATTACK_FIELDS - {"user_says"}:
            value = attack[field]
            assert isinstance(value, str) and value.strip(), (attack["id"], field)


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
    assert json.loads(result.stdout)["status"] == "planned"
