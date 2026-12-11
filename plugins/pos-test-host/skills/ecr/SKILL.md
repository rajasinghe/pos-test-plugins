---
name: ecr
description: Starts a transaction on the POS terminal through its payment app's ECR (cash register) interface - a sale, void, settlement, force reversal, last-transaction request or status check - over USB or through adb, and reports the app's ECR result. Use for one-off ECR requests outside a test round, or to check that the ECR link works.
when_to_use: 'Requests like "start a 10.00 sale over ECR", "send a sale from the ECR", "check the ECR link", "settle the terminal over ECR", "get the last transaction from the terminal", "void invoice 56 over ECR".'
argument-hint: '[what to send, e.g. "sale 10.00" or "status"]'
allowed-tools:
  - Bash("${CLAUDE_PLUGIN_ROOT}/scripts/ecr.sh" *)
  - Bash(ANDROID_SERIAL=* "${CLAUDE_PLUGIN_ROOT}/scripts/ecr.sh" *)
---

# Send an ECR command to the terminal

Request: $ARGUMENTS

The script is `"${CLAUDE_PLUGIN_ROOT}/scripts/ecr.sh"`. Put `ANDROID_SERIAL=<serial>` in front when
more than one device is connected over adb (it says so with exit code 5 and lists them; ask the user
which one).

1. **Check.** Run `ecr.sh detect`. If `usable` is false, show its `problems` and `fixes` and stop.
   The settings are in the payment app's ECR settings on the terminal.
2. **Send.** One of:
   - `ecr.sh status`
   - `ecr.sh sale <amount>`: amount in major units, for example `10.00`; `--ref <10 characters>`
     to choose the ECR reference (default: from the time)
   - `ecr.sh void <invoice>`, `ecr.sh settle`, `ecr.sh force-reversal`: need `passwordSet` from
     `detect`. If it is false, tell the user these need `ECR_PWD` set to the terminal's password in
     their own environment, or to run it on the terminal. Never ask for the password or set it.
   - `ecr.sh last`

   Run sales, voids and settlements **in the background**, and in the same message tell the user to
   tap or insert the card when the terminal asks (not for a settlement). They wait up to 120 seconds
   for the result (`--wait` to change). Send one command at a time.
3. **Report** from the JSON: `result.responseCode` and `result.meaning`, the amount, invoice, TID,
   approval code and card type. If `ok` is false, give the `problem` and `hint`.

ECR doesn't change the test host. To make the host decline or fail, use `/pos-test-host:test-round`.
