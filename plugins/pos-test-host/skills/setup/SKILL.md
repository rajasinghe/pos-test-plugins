---
name: setup
description: Checks that this machine is ready to test a POS terminal with the pos-test-host plugin - the MCP connection to the test host, the terminal over adb, and that the terminal sends to the same host and uses the same TID. Read only. Use once after installing the plugin, or when a test round can't see the terminal's transactions.
when_to_use: 'After installing pos-test-host, or for requests like "set up pos testing", "check my pos test setup", "why does the host not see my terminal".'
allowed-tools:
  - Bash("${CLAUDE_PLUGIN_ROOT}/scripts/check-setup.sh")
  - Bash("${CLAUDE_PLUGIN_ROOT}/scripts/check-setup.sh" *)
---

# Check the POS test setup

Check everything below, then report. This changes nothing: no overrides, no settings, no files.

## 1. The host, through MCP

Call the `pos-host` MCP tools:

- `host_info`. Note `tid`, `agent`, `profile.name`, `terminalAddress` and `listener`.
- `check_overrides`. Note any overrides already on this TID and `allTerminalsSettlementReject`.

If the tools are missing or the calls fail, the plugin's MCP server isn't connected. Ask the user to
run `/mcp` and look at `pos-host`. A connection error there usually means a wrong host address in the
plugin's settings, the host being down, or a firewall. The settings are changed with
`/plugin` (pos-test-host, Configure) or in a terminal with `claude plugin configure pos-test-host`.

## 2. This machine and the terminal

Run `"${CLAUDE_PLUGIN_ROOT}/scripts/check-setup.sh"`. It prints the adb device, the payment app in
the foreground, the address the terminal last connected to, the TID it sent, and any MCP entries the
user added by hand that point at a test host.

## 3. Compare and report

Give one line per check, each marked OK, PROBLEM or UNKNOWN, then what to do about each problem:

| Check | OK when |
|---|---|
| MCP connected | `host_info` answered |
| Your TID | `host_info.tid` equals the `terminalId` in the terminal's settings |
| Terminal sends to this host | the terminal's last connection equals `host_info.terminalAddress` |
| Terminal over adb | exactly one usable device (or `ANDROID_SERIAL` set) |
| Payment app | a payment app is in the foreground, or was running recently |
| Clean start | no overrides on this TID, listener not suspended, no all-terminals settlement reject |
| No duplicate tools | no hand-added MCP entry points at a test host |

Notes for the report:

- **Different TID.** The host only shows this agent transactions for its own TID. Either change the
  plugin's TID setting to the terminal's, or the terminal's TID, after checking with the team that it
  is assigned to this user.
- **Different address.** The terminal's host setting must be the `terminalAddress` value. It is in
  the payment app's acquirer or host settings. `terminalAddress` is null on hosts older than this
  check: then show both values and ask the user to confirm.
- **No connection in the log.** The terminal hasn't sent anything since its log was cleared. Ask the
  user to run one sale, then run this check again.
- **Leftover overrides.** List them with who set them. Clear them only if the user asks: another
  tester may be relying on them.
- **Hand-added entries.** They duplicate the plugin's tools under another name. Show the
  `claude mcp remove <name>` command for each (with `-s user` or `-s local` to match its scope), and
  let the user run it.
- **No adb or no device.** Tests can still run, checked on the host side only. Say so.

End with one line saying whether the user can start a test round with `/pos-test-host:test-round`.
