#!/bin/sh
# Gathers what the pos-test-host setup skill checks on this machine: the terminal over adb, the
# host and TID it last used, and hand-added MCP entries that would duplicate the plugin's tools.
# Read only: it changes nothing on the machine or the terminal.

echo "== Terminal over adb"
ADB=$(command -v adb 2>/dev/null)
for c in "$ANDROID_HOME/platform-tools/adb" "$ANDROID_SDK_ROOT/platform-tools/adb" "$HOME/Android/Sdk/platform-tools/adb"; do
  [ -z "$ADB" ] && [ -x "$c" ] && ADB=$c
done
if [ -z "$ADB" ]; then
  echo "adb: NOT FOUND (install Android platform-tools to check the terminal's side)"
else
  echo "adb: $ADB"
  DEVICES=$("$ADB" devices | awk 'NR > 1 && $2 == "device" { print $1 }')
  OTHER=$("$ADB" devices | awk 'NR > 1 && NF >= 2 && $2 != "device" { print $1 " (" $2 ")" }')
  [ -n "$OTHER" ] && echo "not usable: $OTHER   (unauthorized: accept the prompt on the terminal; offline: replug)"
  if [ -z "$DEVICES" ]; then
    echo "devices: NONE (check the USB cable and that USB debugging is on)"
  else
    for d in $DEVICES; do
      if [ -n "$ANDROID_SERIAL" ] && [ "$d" != "$ANDROID_SERIAL" ]; then continue; fi
      MODEL=$("$ADB" -s "$d" shell getprop ro.product.model | tr -d '\r')
      APP=$("$ADB" -s "$d" shell dumpsys activity activities 2>/dev/null | grep -m1 -E "ResumedActivity" | sed -E 's/.* ([a-z0-9_.]+)\/.*/\1/' | tr -d '\r')
      echo "device: $d  model: $MODEL  foreground app: ${APP:-unknown}"
      LOG=$("$ADB" -s "$d" logcat -d -v time 2>/dev/null)
      HOSTLINE=$(printf '%s\n' "$LOG" | grep -a "onConnect host=" | tail -1)
      PARAM=$(printf '%s\n' "$LOG" | grep -a "Connect server, param" | tail -1)
      if [ -n "$HOSTLINE" ]; then
        echo "last connection: $(printf '%s' "$HOSTLINE" | cut -c1-18) to $(printf '%s' "$HOSTLINE" | sed -E 's/.*onConnect host=([^,]+).*/\1/')"
      else
        echo "last connection: none in the log buffer (run one transaction, then check again)"
      fi
      if [ -n "$PARAM" ]; then
        echo "terminal settings: $(printf '%s' "$PARAM" | grep -o -E "name='[^']*'|nii='[^']*'|terminalId='[^']*'|merchantId='[^']*'" | tr '\n' ' ')"
      fi
      if [ -z "$ANDROID_SERIAL" ] && [ "$(printf '%s\n' "$DEVICES" | grep -c .)" -gt 1 ]; then
        echo "note: more than one device; set ANDROID_SERIAL to the one under test"
      fi
    done
  fi
fi

echo
echo "== MCP entries added by hand that point at a POS test host"
python3 -I - "$PWD" <<'PY'
import json, os, sys
cwd = sys.argv[1]
found = []
def scan(where, servers):
    for name, cfg in (servers or {}).items():
        url = str((cfg or {}).get("url", ""))
        if "/mcp/" in url or name in ("pos-host", "pos-host-vm", "pos-host-local"):
            found.append(f"{where}: {name} -> {url}")
try:
    d = json.load(open(os.path.expanduser("~/.claude.json")))
    scan("user scope (~/.claude.json)", d.get("mcpServers"))
    for path, proj in (d.get("projects") or {}).items():
        if cwd == path or cwd.startswith(path.rstrip("/") + "/"):
            scan(f"local scope for {path}", proj.get("mcpServers"))
except FileNotFoundError:
    pass
except Exception as e:
    print(f"could not read ~/.claude.json: {e}")
for p in [os.path.join(cwd, ".mcp.json")]:
    try:
        scan(f"project file {p}", json.load(open(p)).get("mcpServers"))
    except FileNotFoundError:
        pass
    except Exception as e:
        print(f"could not read {p}: {e}")
print("\n".join(found) if found else "none")
PY
