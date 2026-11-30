# Changelog

All notable changes to Decoyhouse are listed here, newest first.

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
