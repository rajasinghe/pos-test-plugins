# pos-test-host: Claude Code plugin for POS terminal testing

Lets Claude test a POS terminal against the POS test host. Claude sets how the host answers your
terminal (declines, receive errors, dropped connections, corrupted replies, settlement rejects)
through the host's MCP endpoint, starts each transaction through the payment app's ECR interface (or
you run it from the terminal's menus), and checks the host's side and the terminal's own log and
reports pass or fail. With ECR, your only job is to tap or insert the card.

It contains:

- **The `pos-host` MCP connection.** Claude claims your terminal's terminal IDs (TIDs) on the host,
  one per acquirer, and works only on those. Other people's agents can't use TIDs you hold, and yours
  can't use theirs.
- **`/pos-test-host:setup`**: checks your machine and terminal, finds the terminal's acquirers and
  TIDs, and claims them once you agree.
- **`/pos-test-host:test-round`**: runs a round of tests. With no arguments it runs the standard
  round: normal sale, decline, receive error, reversal, and settlement with batch upload.
- **`/pos-test-host:ecr`**: sends one ECR command (a sale, void, settlement, last transaction or
  status check) outside a test round, for example "start a 10.00 sale over ECR".

## Before you start

- Claude Code 2.1.275 or later, signed in.
- If this repository is private: read access to it on GitHub, with git able to reach it from your
  machine (an SSH key on GitHub, or `gh auth login` then `gh auth setup-git`). Without an SSH key,
  also set `CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1`.
- **Terminals assigned to you**, with TIDs nobody else uses. You don't type the TIDs anywhere: setup
  reads them from the terminal. The host has no login, so claims stop accidents, not misuse.
- **A name of your own**, used as your agent's name. Two people with the same name count as one.
- The test host's address, for example `pos-host.internal:8590`.
- For the terminal checks: Android platform-tools (`adb`), the terminal on USB with USB debugging on.
  Without them Claude checks the host's side only.
- For starting transactions over ECR (optional): Python 3.8 or later, and the payment app's ECR
  turned on (see [Starting transactions over ECR](#starting-transactions-over-ecr)).

## Install

Once, in a terminal:

```bash
claude plugin marketplace add rajasinghe/pos-test-plugins
```

```bash
claude plugin install pos-test-host@pos-test-plugins --config host=<host address> --config agent_name=<your name>
```

Without the `--config` values, Claude Code asks for them when the plugin is enabled. The same can
be done inside Claude Code with `/plugin marketplace add` and `/plugin install`.

If you added the MCP server by hand before (`claude mcp add ... pos-host ...`), remove that entry
so the tools don't appear twice:

```bash
claude mcp remove pos-host
```

## Use

Point your terminal at the host's terminal address (ask the team, or run setup and read
`terminalAddress`). Then in Claude Code:

```
/pos-test-host:setup
```

It finds your terminal's acquirers and their TIDs, asks you to confirm they are yours, and claims
them. Fix anything it reports, then:

```
/pos-test-host:test-round
```

Or ask for specific tests, for example `/pos-test-host:test-round a 51 decline and a receive error on
the sale only`, or just ask Claude in your own words. With ECR, Claude starts each transaction and tells you when
to present the card. Without it, Claude tells you what to run on the terminal before each test; say
when it's done.

If your terminal has several acquirers with different TIDs, Claude asks which one to test, or runs
the round on each in turn.

Every override Claude sets shows in the desktop app's Overrides tab with an MCP badge and your name.
Overrides expire on their own, and Claude clears what it set at the end of a round.

## Claims

- A claim on a TID ends after some hours without use (8 by default), or at most a day after it was
  made. Ask Claude to release your terminal when you're done, so a colleague can use it straight away.
- If setup says a TID is held by someone else, ask them to release it, or wait for it to expire. The
  desktop app's Overrides tab shows who holds which TID; it can't release claims, so nobody's test
  is cut off midway.
- Moving to another terminal: run `/pos-test-host:setup` again on it. With two terminals plugged in,
  setup asks which one is under test.

## Starting transactions over ECR

The CBA payment apps (SBC, HNB and others with the same ECR module) take commands from a cash
register. Claude uses that to start sales, voids and settlements, so nobody has to work the menus.

1. **On the terminal**, in the payment app's ECR settings: turn ECR on, set the format (response
   type) to **Fixed_Length**, and the mode to **USB**, or **TCP_IP** on Windows. Go back to the app's
   home screen so the settings take effect.
2. **On your machine**, nothing to install beyond Python 3. Claude reaches the app:
   - mode USB: through the terminal's USB serial port (Linux and macOS). On Linux you need to be in
     the port's group: `sudo usermod -aG dialout $USER`, then log in again.
   - mode TCP_IP: through `adb forward` over the same USB cable, on any OS, no Wi-Fi needed.
3. **Void and settlement** need the terminal's password. Claude never asks for it. To let it run
   them, set `ECR_PWD` yourself, for example in `~/.claude/settings.json`:
   `{"env": {"ECR_PWD": "<password>"}}`. Settlement uses the settlement password, void the void
   password; if they differ, set the one you need. Without it, Claude asks you to run those on the
   terminal.

`/pos-test-host:setup` checks all of this. Leave the payment app on its home screen between tests,
and close the desktop app's ECR Simulator if it holds the same port.

## Upgrading from 0.1.0

Version 0.1.0 asked for your TID at install and stayed locked to it. From 0.2.0 Claude claims TIDs
instead. After updating, start a new session and run `/pos-test-host:setup`. The old TID setting is
no longer used.

## Change your settings

```bash
claude plugin configure pos-test-host
```

Or in Claude Code: `/plugin`, then pos-test-host, Configure. Start a new session afterwards.

## Updates

```bash
claude plugin marketplace update pos-test-plugins
```

```bash
claude plugin update pos-test-host@pos-test-plugins
```

Or turn on auto-update for the `pos-test-plugins` marketplace under `/plugin`, Marketplaces.

## For maintainers

- The plugin lives in `plugins/pos-test-host/`, and the marketplace file in `.claude-plugin/` at the
  repository root. The test host itself is a separate project; this repository only talks to its MCP
  endpoint.
- Tests for the ECR script: `python3 -m unittest discover tests` from the repository root. They use
  fake terminals (a pty pair for USB, a local TCP server), so no terminal is needed.
- Raise `version` in `plugins/pos-test-host/.claude-plugin/plugin.json` with every change, or users
  won't receive it.
- Check before pushing: `claude plugin validate plugins/pos-test-host` and `claude plugin validate .`.
  Notes about a licence, icon or privacy policy are for Anthropic's public plugin directory and don't
  apply here.
- Try a change locally: `claude --plugin-dir plugins/pos-test-host`, or add this folder as a local
  marketplace with `claude plugin marketplace add <path to this repository>`.
- The error-scenario table in `skills/test-round/scenarios.md` is a copy of the "Error scenarios"
  section in the host's README. When the host gains a fault type or an MCP tool, update the table and
  the skills here and raise the version.
