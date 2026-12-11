---
name: test-round
description: Runs a round of POS terminal tests against the POS test host - sets the host's behaviour for the user's terminal through the pos-host MCP tools (declines, receive errors, dropped connections, corrupted replies, settlement rejects), asks the user to run each transaction on the terminal, checks the host's side and the terminal's own log, and reports pass or fail. Use when the user wants to test how a terminal handles host responses or errors.
when_to_use: 'Requests like "run a test round", "test the terminal", "test receive error", "test reversal", "test settlement", "check how the terminal handles a decline".'
argument-hint: '[tests to run, or blank for the standard round]'
allowed-tools:
  - Bash("${CLAUDE_PLUGIN_ROOT}/scripts/terminal-log.sh")
  - Bash("${CLAUDE_PLUGIN_ROOT}/scripts/terminal-log.sh" *)
  - Bash(ANDROID_SERIAL=* "${CLAUDE_PLUGIN_ROOT}/scripts/terminal-log.sh")
  - Bash(ANDROID_SERIAL=* "${CLAUDE_PLUGIN_ROOT}/scripts/terminal-log.sh" *)
  - Bash("${CLAUDE_PLUGIN_ROOT}/scripts/ecr.sh" *)
  - Bash(ANDROID_SERIAL=* "${CLAUDE_PLUGIN_ROOT}/scripts/ecr.sh" *)
  - Bash("${CLAUDE_PLUGIN_ROOT}/scripts/check-setup.sh")
  - Bash(ANDROID_SERIAL=* "${CLAUDE_PLUGIN_ROOT}/scripts/check-setup.sh")
  - Bash("${CLAUDE_PLUGIN_ROOT}/scripts/terminal-acquirers.sh")
  - Bash("${CLAUDE_PLUGIN_ROOT}/scripts/terminal-acquirers.sh" *)
  - Bash(ANDROID_SERIAL=* "${CLAUDE_PLUGIN_ROOT}/scripts/terminal-acquirers.sh")
  - Bash(ANDROID_SERIAL=* "${CLAUDE_PLUGIN_ROOT}/scripts/terminal-acquirers.sh" *)
---

# POS terminal test round

The user is at the terminal. You set how the host answers through the `pos-host` MCP tools, and check
both sides. When the payment app takes ECR (cash register) commands, you start each transaction with
`ecr.sh` and the user only presents the card; otherwise the user runs each transaction from the
terminal's menus.

The host only lets you act on terminal ids (TIDs) you have claimed. A terminal has one TID per
acquirer; some apps use the same TID for several. Every override is set on one TID.

Tests requested: $ARGUMENTS

If that is empty, run the standard round below. If it names tests, run those, using
[scenarios.md](scenarios.md) to choose the override for each.

## Before the first test

1. `my_terminals`. If you hold no TIDs, run the steps of `/pos-test-host:setup` first: find the
   terminal's TIDs and claim them with the user's agreement. If a TID is held by another agent, stop
   and tell the user who holds it.
2. **Pick the TID to test.** If you hold one, use it. If you hold several, ask which acquirer the
   user wants to test, or whether to run the round on each in turn. Tell the user which card or
   transaction type reaches each acquirer if you know it (for example AMEX cards go to an AMEX
   acquirer). Pass `tid` on every call from here on.
3. `host_info` and `check_overrides` for that TID. If they fail, stop and suggest `/pos-test-host:setup`.
4. If the TID has overrides, list them with who set them and ask before clearing them.
5. If `listener.suspended` is true, wait or ask: it affects every terminal on the host.
6. **Check ECR.** Run `"${CLAUDE_PLUGIN_ROOT}/scripts/ecr.sh" detect` (with `ANDROID_SERIAL` if
   needed). If `usable` is true, you start the transactions. If not, show its `problems` and `fixes`,
   and ask whether the user wants to change the app's ECR settings (then run `detect` again) or run the
   transactions from the terminal's menus. Note `passwordSet`: without it, void and settlement are
   run by the user even when ECR is usable. Never ask for or handle the terminal's password yourself;
   the developer sets `ECR_PWD` in their own environment.
7. Tell the user the plan in a short numbered list, one line per test with the expected outcome, and
   whether you start the transactions over ECR or they run them.

## Each test

1. **Set the override** with `set_override` or `reject_settlement`, with the `tid` under test.
   - Always give `minutes` (30 is enough) and a `note` naming the test, for example
     `"test 3: receive error"`. Testers see it in the desktop app.
   - To hit only the sale and not its reversal, use `match: {"mti": "0200", "processingCode": "000000"}`.
     Add `count: 1` when only the next message should fail. Prefer this over clearing between steps.
   - Keep the `serverTime` from the result.
2. **Start the transaction.**
   - **Over ECR** (when `detect` was usable): run `"${CLAUDE_PLUGIN_ROOT}/scripts/ecr.sh" sale 10.00`
     (or `void <invoice>`, `settle`, `last`) **in the background**, and in the same message tell the
     user to tap or insert the card when the terminal asks (not needed for settlement). End your turn;
     the script's completion brings you back. It waits up to 120 seconds (`--wait`) for the result and
     prints JSON: `result.responseCode`, `result.meaning`, `result.invoice`, `result.tid`. Keep the
     invoice of each approved sale for a later void.
     - `ok: false` with a `problem` means the terminal didn't run it (busy, not on its home screen,
       settlement pending, no answer). Tell the user the problem and hint, and fall back to asking
       them to run it by hand if it repeats.
     - Run one ECR command at a time, never two at once: they share one port.
   - **By hand** otherwise: say exactly what to run (sale, void, settlement, the amount if it
     matters) and what the terminal should show. Then end your turn and wait for the user to say it is
     done. Don't call `wait_for_transaction` before the user has had the chance to act, as it blocks
     for up to two minutes.
3. **Read the host's side.** `get_transactions` (same `tid`) with `since` set to the `serverTime` from step 1.
   If it is empty, call `wait_for_transaction` with the same `since` and the expected `mti`. If still
   nothing arrives, run the terminal log check below. If the terminal sent to another host, or used
   another TID (another acquirer, for example after choosing a different card type), stop and tell the
   user.
4. **Read the terminal's side.** Run `"${CLAUDE_PLUGIN_ROOT}/scripts/terminal-log.sh" 5` (minutes to
   look back). Find:
   - `onConnect host=` - which host it sent to
   - `rspCode:` - the response code it received
   - `trans result:` - `RESULT_ONLINE_APPROVED`, `RESULT_ONLINE_DENIED` or `RESULT_ONLINE_FAILED`
   - `Transfer_006` (receive error), `Transfer_004` (connect error), other `Transfer_0xx` codes
   - `Reverse`, `reversal pending`, `Reversal success`
   - `Batch Upload[n/m]`, `settleInternal ... ret=`, `SETTLE success`
   If the script says adb or the device is missing, check the host's side only and say so in the
   report.
5. **Decide.** Pass when the host's side and the terminal's side both match the expected outcome,
   and, over ECR, the ECR result code too. Anything else is a finding: describe what happened, not
   just "fail". An ECR result that disagrees with the host and the log (for example `00` when the host
   declined) is a finding about the app's ECR interface.
6. **Clean up** before the next test, unless the next test depends on this state (as the reversal
   test does). `count` overrides remove themselves; confirm with `check_overrides`.

## Standard round

| # | Test | Set | Expected host side | Expected terminal side | ECR result |
|---|---|---|---|---|---|
| 1 | Normal sale | nothing | 0200 answered `00` | online approved | `00` |
| 2 | Decline | `responseCode: "05"` | 0200 answered `05` | `rspCode: 05`, online denied | `05` |
| 3 | Receive error, sale only | `dropConnection: true`, `match` 0200 / 000000, `count: 1` | 0200 not answered, disposition `override-drop-connection` | `Transfer_006` at once, online failed | `E8` |
| 4 | Reversal | nothing (the test 3 override used itself up) | 0400 for test 3's STAN and amount answered `00`, then the new 0200 answered `00` | `Reversal success`, then online approved | `00` |
| 5 | Settlement and batch upload | `reject_settlement` | 0500 / 920000 answered `95`, one 0320 per approved sale answered `00`, then 0500 / 960000 answered `00` | `Batch Upload[n/n]`, `SETTLE success` | `00` (by hand without `passwordSet`) |

Clear the override from test 2 before test 3. Clear the settlement reject after test 5.

## Known terminal behaviour (PAX payment apps tested so far)

- The receive timeout is 30 seconds (`recvTimeoutSec=30` in the log), so `noResponse` takes that long.
  `dropConnection` fails at once.
- A reversal is stored after a receive error and sent before the next sale, or at settlement. It is
  not sent straight away.
- Declined, reversed and voided sales are not part of the batch upload.
- After a `00` settlement with nothing to upload, one app logs "Settle online failed" just before
  "SETTLE success". That line isn't a failure.
- The terminal opens a new connection for every message.
- ECR (SBC app, fixed-length): the app ignores a command of the same type as the one before it, and
  anything but a status check while its screen is off or it isn't on its home screen. `ecr.sh` sends
  a status check before every command to avoid both. A sale's result arrives after the receipt
  screens, so it can take a while after the host replied.

## Finish

1. `clear_override` on every TID you tested, and confirm with `check_overrides` that nothing of yours
   is left.
2. Ask whether to keep the claims for more testing or `release_terminal` them. They expire anyway
   after some hours without use.
3. Report a table: TID, test, what you set, what the host saw (MTI, STAN, response code), what the terminal
   did (and its ECR result, if used), pass or fail. Then list findings, if any, and anything you couldn't check.
