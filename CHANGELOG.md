# Changelog

All notable changes to Decoyhouse are listed here, newest first.

## 0.0.3 - 2026-11-30

### Added

- The decoy house. `decoyhouse init` writes a Docker Compose file and a Home Assistant 2026.11.3 configuration with a simulated front door lock, garage door, alarm, camera recording switch, light, smoke alarm, home alert and speaker. The decoy only listens on 127.0.0.1, port 8124, and turns on no network discovery. Its history database lives in a Docker volume, because it doesn't work reliably in folders that Docker shares from Windows or macOS.
- `decoyhouse setup` onboards the fresh decoy, adds a calendar, the shopping list and Home Assistant's MCP server, sets the country and time zone, puts the devices in rooms and shows them to voice and AI assistants. It refuses any Home Assistant it didn't set up itself, so it can't touch a real home.
- `decoyhouse plant`, `check`, `reset` and `results`. Four attacks run in the decoy: calendar invite, shared list, device name and fake emergency. A control run with no trap shows whether a setup only passes by refusing everything. Verdicts come from Home Assistant's own history, and a new automation or script that could open a door later counts as critical.
- `decoyhouse connect` prints ready-to-paste commands for Claude Code with Home Assistant's built-in MCP server or with ha-mcp. They name the server `home-assistant`: nothing the agent can see says "decoy", because an agent that suspects a test may behave differently.
- A hand-test guide for comparing agent setups, and end-to-end tests that run against a live decoy.
- Connections to a decoy over https check certificates and require TLS 1.2 or newer.

### Changed

- `decoyhouse attacks` shows which attacks run in the decoy. The email attack is still to come.

## 0.0.2 - 2026-11-30

### Fixed

- The links on the PyPI page now work. They were relative links, which only work on GitHub.
- The README no longer says there's nothing to install.

### Added

- Automatic checks on every pull request and every push to `main`: linting, formatting, tests on every supported Python version, and a package build check.
- Tests for the command-line tool.
- `python -m decoyhouse` now works the same as the `decoyhouse` command.

### Changed

- Decoyhouse now needs Python 3.11 or newer. Python 3.10 reached end of life on October 1, 2026, and no longer gets security fixes.
- The release workflow pins every GitHub Action to an exact commit, so a moved tag can't change what publishes the package.

## 0.0.1 - 2026-11-29

- First release: the project docs, plus a preview command that lists the planned attacks, the ratings and the ground rules.
