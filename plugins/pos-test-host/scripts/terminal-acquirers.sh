#!/bin/sh
# Lists a POS terminal's acquirers with their terminal ID (TID) and merchant ID (MID), so an agent
# knows which TIDs to claim on the test host. Read only.
#
# Two sources, both shown:
# - config: the payment app's acquirer table. Only readable when the app is a debug build (adb
#   run-as). Lists every acquirer, used or not. Only the acquirer table is read; the copy is deleted.
# - log: the acquirer the app logs before each message it sends. Lists only acquirers used since the
#   terminal's log was last cleared, with when and where they last connected.
# The IP and port in the config are not always where the terminal sends: some apps override them.
# Trust the log's "connected to" for that.
#
# Usage: terminal-acquirers.sh [package]
#   package  the payment app, default: the app in the foreground
# Set ANDROID_SERIAL to pick a terminal when more than one is connected over adb.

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
  exit 4
fi
if [ "$COUNT" -gt 1 ] && [ -z "$ANDROID_SERIAL" ]; then
  echo "More than one device is connected. Set ANDROID_SERIAL to the terminal under test:" >&2
  for d in $DEVICES; do
    echo "  $d  $("$ADB" -s "$d" shell getprop ro.product.model | tr -d '\r')" >&2
  done
  exit 5
fi

PKG=$1
if [ -z "$PKG" ]; then
  PKG=$("$ADB" shell dumpsys activity activities 2>/dev/null | grep -m1 ResumedActivity | sed -E 's/.* ([A-Za-z0-9_.]+)\/.*/\1/' | tr -d '\r')
fi
echo "Terminal: $("$ADB" get-serialno | tr -d '\r') $("$ADB" shell getprop ro.product.model | tr -d '\r'), payment app: ${PKG:-unknown}"

echo
echo "== From the app's configuration"
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT INT TERM
DB_OK=
if [ -n "$PKG" ] && "$ADB" shell run-as "$PKG" ls databases 2>/dev/null | tr -d '\r' | grep -qx "data.db"; then
  for f in data.db data.db-wal data.db-shm; do
    "$ADB" exec-out run-as "$PKG" cat "databases/$f" > "$TMP/$f" 2>/dev/null
  done
  python3 -I - "$TMP/data.db" <<'PY' && DB_OK=1
import sqlite3, sys
try:
    c = sqlite3.connect(f"file:{sys.argv[1]}?mode=ro", uri=True)
    cols = {r[1].lower(): r[1] for r in c.execute('pragma table_info("acquirer")')}
    if "terminal_id" not in cols:
        sys.exit(1)
    pick = [cols.get(k) for k in ("acquirer_name", "nii", "terminal_id", "merchant_id", "host_name", "ip", "port")]
    sql = "select " + ", ".join(f'"{p}"' if p else "null" for p in pick) + ' from "acquirer"'
    rows = c.execute(sql).fetchall()
    print(f"{'acquirer':<16} {'NII':<5} {'TID':<10} {'MID':<16} {'host name':<12} configured IP:port")
    for name, nii, tid, mid, host, ip, port in rows:
        print(f"{str(name or ''):<16} {str(nii or ''):<5} {str(tid or ''):<10} {str(mid or ''):<16} {str(host or ''):<12} {ip or ''}:{port or ''}")
    tids = sorted({str(r[2]).strip() for r in rows if r[2]})
    print(f"TIDs: {', '.join(tids) if tids else 'none'}")
except Exception:
    sys.exit(1)
PY
fi
if [ -z "$DB_OK" ]; then
  echo "not readable (the payment app is not a debug build, or its database has another layout); see the log below"
fi

echo
echo "== From the terminal's log (acquirers used since the log was cleared)"
"$ADB" logcat -d -v time > "$TMP/log" 2>/dev/null
python3 -I - "$TMP/log" <<'PY'
import re, sys
seen, host = {}, None
param = re.compile(r"Connect server, param.*?name='([^']*)', nii='([^']*)', terminalId='([^']*)', merchantId='([^']*)'")
for line in open(sys.argv[1], encoding="utf-8", errors="replace"):
    when = line[:18]
    m = re.search(r"onConnect host=([^,\s]+)", line)
    if m:
        host = m.group(1)
        # The connection that follows a "Connect server" line belongs to that acquirer.
        pending = [v for v in seen.values() if v[3] is None]
        if pending:
            max(pending, key=lambda v: v[2])[3] = host
    m = param.search(line)
    if m:
        seen[(m.group(1), m.group(3))] = [m.group(2), m.group(4), when, None]
if not seen:
    print("none: run one transaction on each acquirer, then run this again")
else:
    print(f"{'acquirer':<16} {'NII':<5} {'TID':<10} {'MID':<16} {'last used':<19} connected to")
    for (name, tid), (nii, mid, when, to) in sorted(seen.items(), key=lambda kv: kv[1][2]):
        print(f"{name:<16} {nii:<5} {tid:<10} {mid:<16} {when:<19} {to or '?'}")
    print("TIDs: " + ", ".join(sorted({tid for (_, tid) in seen})))
PY
