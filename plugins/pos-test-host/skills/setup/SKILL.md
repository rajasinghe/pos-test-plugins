---
name: setup
description: Gets this machine ready to test a POS terminal with the pos-test-host plugin - checks the MCP connection to the test host and the terminal over adb, finds the terminal's acquirers and their terminal ids (TIDs), claims those TIDs on the host with the user's agreement, and checks the terminal sends to this host. Use once per terminal, or when a test round can't see the terminal's transactions.
when_to_use: 'After installing pos-test-host, when starting on another terminal, or for requests like "set up pos testing", "check my pos test setup", "claim my terminal", "why does the host not see my terminal".'
allowed-tools:
  - Bash("${CLAUDE_PLUGIN_ROOT}/scripts/check-setup.sh")
  - Bash("${CLAUDE_PLUGIN_ROOT}/scripts/check-setup.sh" *)
  - Bash("${CLAUDE_PLUGIN_ROOT}/scripts/terminal-acquirers.sh")
  - Bash("${CLAUDE_PLUGIN_ROOT}/scripts/terminal-acquirers.sh" *)
  - Bash(ANDROID_SERIAL=* "${CLAUDE_PLUGIN_ROOT}/scripts/check-setup.sh")
  - Bash(ANDROID_SERIAL=* "${CLAUDE_PLUGIN_ROOT}/scripts/terminal-acquirers.sh")
  - Bash(ANDROID_SERIAL=* "${CLAUDE_PLUGIN_ROOT}/scripts/terminal-acquirers.sh" *)
  - Bash("${CLAUDE_PLUGIN_ROOT}/scripts/ecr.sh" detect)
  - Bash("${CLAUDE_PLUGIN_ROOT}/scripts/ecr.sh" status)
  - Bash(ANDROID_SERIAL=* "${CLAUDE_PLUGIN_ROOT}/scripts/ecr.sh" detect)
  - Bash(ANDROID_SERIAL=* "${CLAUDE_PLUGIN_ROOT}/scripts/ecr.sh" status)
---

# Set up POS testing

Work through these steps, then report. Nothing here changes the terminal or this machine; the ECR
status check only wakes the terminal's screen. The only change on the host is claiming TIDs, and only
after the user agrees.

## 1. The host, through MCP

Call the `pos-host` MCP tools `host_info` and `my_terminals`. Note `agent`, `profile.name`,
`terminalAddress`, `listener`, and the TIDs already held.

If the tools are missing or fail, the plugin's MCP server isn't connected. Ask the user to run `/mcp`
and look at `pos-host`. A connection error there usually means a wrong host address in the plugin's
settings, the host being down, or a firewall. The settings change with `/plugin` (pos-test-host,
Configure) or `claude plugin configure pos-test-host` in a terminal.

## 2. This machine and the terminal

Run `"${CLAUDE_PLUGIN_ROOT}/scripts/check-setup.sh"`. It prints each terminal connected over adb
(serial, model, the app in the foreground, the address it last connected to, the TID it last used)
and any MCP entries the user added by hand that point at a test host.

If more than one device is connected, ask the user which one is under test, and put
`ANDROID_SERIAL=<serial>` in front of every script call from then on.

## 3. The terminal's acquirers and TIDs

Run `"${CLAUDE_PLUGIN_ROOT}/scripts/terminal-acquirers.sh"` (with `ANDROID_SERIAL` if needed). It
lists acquirers from two places:

- **The app's configuration**: every acquirer, with NII, TID and MID. Only available when the payment
  app is a debug build. The configured IP and port aren't always where the terminal sends.
- **The terminal's log**: acquirers used since the log was cleared, with when each was last used and
  the address it actually connected to.

If the log shows a different app's acquirers than the foreground app's configuration, the user
switched apps: go by the app they will test. If neither source lists anything, ask the user to run one
transaction on each acquirer they want to test, then run the script again, or ask them for the TIDs.

## 4. Claim the TIDs

Show the TIDs found, one line per acquirer. Ask the user to confirm the TIDs are assigned to them for
testing, then call `claim_terminal` with them in one call.

- If it says a TID is held by another agent, nothing was claimed. Tell the user who holds it and
  until when. Don't retry with another name or work around it. The holder can release it, or a tester
  can from the desktop app.
- TIDs you already hold are simply renewed.
- If the user only wants some acquirers tested, claim only those.

## 5. ECR

Run `"${CLAUDE_PLUGIN_ROOT}/scripts/ecr.sh" detect`. It reads the payment app's ECR settings and finds
how this machine reaches it; it sends nothing. If `usable` is true, run `ecr.sh status` once: `ok:
true` means test rounds can start transactions themselves and the user only presents the card.

If it isn't usable, list its `problems` and `fixes`. The settings are in the payment app's ECR
settings on the terminal (ECR on, format Fixed_Length, mode USB, or TCP_IP on Windows) and take effect
when the app's home screen shows again. ECR is optional: without it the user runs each transaction
from the menus.

`passwordSet` false means void and settlement can't go over ECR. If the user wants them to, they set
`ECR_PWD` to the terminal's password in their own environment, for example in the `env` section of
`~/.claude/settings.json`. Never ask for the password or set it yourself.

## 6. Compare and report

One line per check, each marked OK, PROBLEM or UNKNOWN, then what to do about each problem:

| Check | OK when |
|---|---|
| MCP connected | `host_info` answered |
| Terminal over adb | the terminal under test is connected and usable |
| TIDs claimed | every TID the user wants to test is in `my_terminals` |
| Terminal sends to this host | the terminal's last connection equals `host_info.terminalAddress` |
| Clean start | no overrides on the claimed TIDs, listener not suspended, no all-terminals settlement reject |
| No duplicate tools | no hand-added MCP entry points at a test host |
| ECR usable (optional) | `ecr.sh detect` usable and `ecr.sh status` ok |

Notes for the report:

- **Different address.** The terminal's host setting must be the `terminalAddress` value. It is in
  the payment app's communication or acquirer settings. If `terminalAddress` is null (an older host),
  show both values and ask the user to confirm.
- **No connection in the log.** The terminal hasn't sent anything since its log was cleared. Ask the
  user to run one sale, then check again.
- **Leftover overrides.** List them with who set them. Clear them only if the user asks.
- **Hand-added entries.** They duplicate the plugin's tools. Show `claude mcp remove <name>` for each
  (with `-s user` or `-s local` to match its scope) and let the user run it.
- **No adb.** Tests can still run, checked on the host side only, and the TIDs must come from the
  user. Say so.

End with one line saying whether the user can start a test round with `/pos-test-host:test-round`.
