#!/bin/sh
# Prints the lines of a POS terminal's Android log that matter for host testing: which host it
# connected to, the response code it got, receive and connect errors, reversals and settlement.
#
# Usage: terminal-log.sh [minutes] [--all]
#   minutes  how far back to read, default 10
#   --all    print every line from the payment app, not just the filtered ones
# Set ANDROID_SERIAL to pick a terminal when more than one is connected over adb.

MINUTES=${1:-10}
MODE=${2:-}
case "$MINUTES" in ''|*[!0-9]*) echo "minutes must be a whole number, got: $MINUTES" >&2; exit 2 ;; esac

ADB=$(command -v adb 2>/dev/null)
for c in "$ANDROID_HOME/platform-tools/adb" "$ANDROID_SDK_ROOT/platform-tools/adb" "$HOME/Android/Sdk/platform-tools/adb"; do
  [ -z "$ADB" ] && [ -x "$c" ] && ADB=$c
done
if [ -z "$ADB" ]; then
  echo "adb not found. Install Android platform-tools or set ANDROID_HOME." >&2
  exit 3
fi

DEVICES=$("$ADB" devices | awk 'NR > 1 && $2 == "device" { print $1 }')
COUNT=$(printf '%s\n' "$DEVICES" | grep -c .)
if [ "$COUNT" -eq 0 ]; then
  echo "No terminal connected over adb. Check the USB cable and that USB debugging is on." >&2
  "$ADB" devices >&2
  exit 4
fi
if [ "$COUNT" -gt 1 ] && [ -z "$ANDROID_SERIAL" ]; then
  echo "More than one device is connected. Set ANDROID_SERIAL to one of:" >&2
  printf '%s\n' "$DEVICES" >&2
  exit 5
fi

# The device's own clock decides the window, so a terminal in another time zone still works.
NOW=$("$ADB" shell date +%s | tr -d '\r')
SINCE=$("$ADB" shell date -d "@$((NOW - MINUTES * 60))" "'+%m-%d %H:%M:%S.000'" | tr -d '\r')
echo "Terminal log from $SINCE (device time), last $MINUTES minutes:"

if [ "$MODE" = "--all" ]; then
  "$ADB" logcat -d -v time -t "$SINCE" | grep -a -i -E "pax|edc|online|trans|settle|revers"
  exit 0
fi

"$ADB" logcat -d -v time -t "$SINCE" \
  | grep -a -E 'onConnect host=|connect done|connect error|Connect server, param|Transfer_0[0-9]+|CommException|onRecv after|rspCode:|trans result:|onUpdateProgressTitle: [A-Za-z]|Reversal success|reversal pending|recordReversal|settleInternal|Settle online failed|SETTLE success|onNoTrans|Batch Upload\[|L@TXN.*TRANSACTION_ENDED|L@SETTLE.*SETTLE_(ABORTED|STAGE)|RESULT_ONLINE' \
  | grep -a -v -E '^\S+ \S+ [A-Z]/[^(]+\( *[0-9]+\):\s+at ' \
  | sed -E "s/(Connect server, param = OnlineParam\{acquirer=Acquirer\{id=[0-9]+, name='[^']*', nii='[^']*', terminalId='[^']*', merchantId='[^']*').*/\1 .../" \
  | cut -c1-220
