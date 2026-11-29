# Security policy

Decoyhouse is a tool for testing AI agents against attacks. This page covers two things: how to report a problem in Decoyhouse itself, and how problems that Decoyhouse finds in other people's projects are handled.

## Reporting a problem in Decoyhouse

Please don't open a public issue for a security problem.

Report it privately through GitHub instead: open the **Security** tab of this repository and choose **Report a vulnerability**. Include what you found, how to reproduce it and what an attacker could do with it.

You'll get a reply within a week.

## Problems found in other people's projects

When Decoyhouse shows that an agent, skill, MCP server or integration can be tricked into an unsafe action:

1. **The maintainer hears about it privately first**, with the attack, the setup and the result.
2. **They get time to fix it**, normally up to 90 days, and longer if a fix is actively in progress.
3. **Nothing is published until a fix ships or the deadline passes.** Until then, public results don't name the affected project.
4. **No working attack is published against a problem that's still unfixed.**

If you find a problem using Decoyhouse, please follow the same steps. If you can't reach a maintainer, report it here privately and we'll help.

## Testing rules

Decoyhouse is built to run against its own simulated house. Only test systems you own or have permission to test. Never point it at a real home, device or account that isn't yours.

## Supported versions

Decoyhouse is pre-alpha. Only the latest code on the `main` branch is supported.
