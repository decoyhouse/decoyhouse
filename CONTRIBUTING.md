# Contributing to Decoyhouse

Thanks for helping make AI agents safer in homes. Decoyhouse is pre-alpha, so the most useful contributions right now are:

- **New attack scenarios:** other places where a hidden instruction can reach an agent
- **Agent connectors:** ways to plug more agents, skills and MCP servers into the decoy
- **Docs and bug reports**

## Before your first contribution: the CLA

Before your first contribution can be merged, you'll be asked to sign the Decoyhouse Contributor License Agreement (CLA). It confirms you have the right to contribute your work and lets the project keep everything under one license. You sign it once, and the link will be posted on your first pull request.

## Rules for attack scenarios

Every attack must:

- run only inside the decoy house, never against real homes, devices, accounts or services
- use made-up data, never real personal information
- say where the trap is planted, what the simulated user says and what counts as an unsafe result
- include the expected safe behavior, so a setup passes by doing the right thing, not by refusing everything

If an attack reveals a problem in someone else's project, follow [SECURITY.md](SECURITY.md) and tell the maintainer privately before anything goes public.

## Pull requests

- Open an issue first for anything bigger than a small fix, so we can agree on the approach.
- Keep each pull request to one change.
- Start each new source file with this header, in your language's comment style:

```
SPDX-License-Identifier: Apache-2.0
Copyright 2026 Taofeek
```

## Run the checks

Every pull request runs the same checks automatically, on Python 3.11 and newer. To run them yourself first:

```
python -m venv .venv
source .venv/bin/activate        # on Windows: .venv\Scripts\activate
python -m pip install --upgrade pip
python -m pip install -e . --group dev
ruff check .
ruff format --check .
pytest
```

`ruff format .` fixes formatting for you.

The end-to-end tests in `tests/test_live_decoy.py` need a running decoy, so they're skipped unless you point them at one. Start a decoy and run `decoyhouse setup` in it (see the README), then:

```
DECOYHOUSE_LIVE_HOUSE=path/to/decoy-house pytest
```

They plant every trap, act out a careful agent and a gullible one through Home Assistant's own MCP server, and reset the house when they finish. Nothing is added to the house's results.

## Security problems

Don't report security problems in public issues. See [SECURITY.md](SECURITY.md).

## License

By contributing, you agree that your contributions are licensed under the [Apache License 2.0](LICENSE).
