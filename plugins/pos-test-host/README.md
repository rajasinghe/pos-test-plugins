# pos-test-host: Claude Code plugin for POS terminal testing

Lets Claude test a POS terminal against the POS test host. Claude sets how the host answers your
terminal (declines, receive errors, dropped connections, corrupted replies, settlement rejects)
through the host's MCP endpoint, you run each transaction on the terminal, and Claude checks the
host's side and the terminal's own log and reports pass or fail.

It contains:

- **The `pos-host` MCP connection**, locked to your own terminal ID. You can't see or change other
  people's terminals.
- **`/pos-test-host:setup`**: checks your machine, terminal and settings. Read only.
- **`/pos-test-host:test-round`**: runs a round of tests. With no arguments it runs the standard
  round: normal sale, decline, receive error, reversal, and settlement with batch upload.

## Before you start

- Claude Code 2.1.275 or later, signed in.
- **Read access to this repository on GitHub**, with git able to reach it from your machine (an SSH
  key on GitHub, or `gh auth login` then `gh auth setup-git`). Without an SSH key, also set
  `CLAUDE_CODE_PLUGIN_PREFER_HTTPS=1`.
- **Your own terminal ID (TID)**, assigned by the team. Don't use someone else's: the host has no
  login and trusts the TID in your settings.
- The test host's address, for example `pos-host.internal:8590`.
- For the terminal checks: Android platform-tools (`adb`), the terminal on USB with USB debugging on.
  Without them Claude checks the host's side only.

## Install

Once, in a terminal:

```bash
claude plugin marketplace add rajasinghe/pos-test-plugins
```

```bash
claude plugin install pos-test-host@pos-test-plugins --config host=<host address> --config pos_tid=<your TID> --config agent_name=<your name>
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

Fix anything it reports, then:

```
/pos-test-host:test-round
```

Or ask for specific tests, for example `/pos-test-host:test-round a 51 decline and a receive error on
the sale only`, or just ask Claude in your own words. Claude tells you what to run on the terminal
before each test; say when it's done.

Every override Claude sets shows in the desktop app's Overrides tab with an MCP badge and your name.
Overrides expire on their own, and Claude clears what it set at the end of a round.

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
