"""Starts transactions on a POS terminal through its payment app's ECR (cash register) interface, so a
test can run without anyone working the terminal's menus. Someone still taps or inserts the card.

Speaks the fixed-length ECR format of the CBA payment apps (SBC, HNB and others with the same ecr
module): CMDCHST#, CMDSALK..., CMDVOID..., CMDSETT..., CMDFORE..., CMDLAST#. Python standard library
only.

Usage: ecr.py <command> [options]
  detect                 the app's ECR settings and how this machine can reach it; sends nothing
  status                 one status check
  sale <amount>          a sale; amount in major units, e.g. 10.00 (--ref: 10-character ECR reference)
  void <invoice>         voids that invoice (password in ECR_PWD)
  settle                 settles (password in ECR_PWD)
  force-reversal         sends a pending reversal (password in ECR_PWD: the void password)
  last                   the last transaction's result
Options: --via auto|usb|adb|tcp  --port <serial port>  --host <ip>  --wait <seconds>  --package <app>
Set ANDROID_SERIAL to pick a terminal when more than one is connected over adb.

Prints one JSON object on stdout and progress lines on stderr. Exit codes: 0 done (a declined sale is
still done), 1 the terminal refused or didn't answer, 2 bad arguments, 3 no adb, 4 no terminal,
5 several terminals and no ANDROID_SERIAL, 6 can't open the ECR link.
"""
import argparse
import decimal
import glob
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import time

TCP_PORT = 5555
RECORD_LEN = 163
SHORT_CODES = ("ERR", "CNA", "TB", "SP")

# The 163-character result record: (name, width).
RECORD = [
    ("invoice", 6), ("batch", 6), ("tid", 8), ("mid", 15), ("host", 6), ("approvalCode", 6),
    ("responseCode", 2), ("rrn", 12), ("pan", 20), ("cardType", 12), ("expiry", 4), ("entryMode", 2),
    ("reserved", 6), ("cardholder", 30), ("amount", 12), ("ecrRef", 10), ("binRef", 6),
]

REFUSALS = {
    "ERR": "The app isn't ready: it isn't on its home screen, or a TLE (encryption) problem.",
    "CNA": "The app couldn't read the command, or a BIN sale dialog is open.",
    "TB": "A transaction is already running on the terminal.",
    "SP": "A settlement is pending. The terminal starts settling by itself; run the command again after it ends.",
}

RESPONSE_CODES = {
    "00": "approved",
    "R2": "the host approved but the terminal failed afterwards; it stored a reversal",
    "E1": "original transaction not found",
    "E2": "duplicate ECR reference",
    "E4": "already voided",
    "E5": "BIN reference mismatch",
    "E6": "connect error: the terminal couldn't reach the host",
    "E7": "card read error",
    "E8": "receive error: no reply from the host",
    "E9": "EMV error",
    "EA": "acquirer error",
    "RP": "reversal pending",
    "TO": "timed out (no card, or no answer on the terminal)",
    "CN": "cancelled on the terminal",
    "ER": "other error, for example a wrong password",
    "PU": "parameter update in progress; run it again shortly",
    "SP": "settlement pending",
}

ENTRY_MODES = {"01": "manual", "02": "swipe", "03": "QR", "05": "chip", "07": "contactless", "80": "fallback"}


class Fail(Exception):
    def __init__(self, code, problem, hint=None, **extra):
        super().__init__(problem)
        self.code, self.problem, self.hint, self.extra = code, problem, hint, extra


def say(msg):
    print(f"{time.strftime('%H:%M:%S')} {msg}", file=sys.stderr, flush=True)


# ---------- adb ----------

def find_adb():
    found = shutil.which("adb")
    if found:
        return found
    for root in (os.environ.get("ANDROID_HOME"), os.environ.get("ANDROID_SDK_ROOT"), os.path.expanduser("~/Android/Sdk")):
        if root:
            for name in ("adb", "adb.exe"):
                p = os.path.join(root, "platform-tools", name)
                if os.path.isfile(p):
                    return p
    return None


class Adb:
    def __init__(self):
        self.path = find_adb()
        if not self.path:
            raise Fail(3, "adb not found.", "Install Android platform-tools or set ANDROID_HOME.")
        out = self.run(["devices"], device=False)
        devices = [l.split()[0] for l in out.splitlines()[1:] if l.strip().endswith("device")]
        wanted = os.environ.get("ANDROID_SERIAL")
        if wanted:
            if wanted not in devices:
                raise Fail(4, f"Terminal {wanted} (ANDROID_SERIAL) isn't connected over adb.", "Connected: " + (", ".join(devices) or "none"))
            self.serial = wanted
        elif not devices:
            raise Fail(4, "No terminal connected over adb.", "Check the USB cable and that USB debugging is on.")
        elif len(devices) > 1:
            raise Fail(5, "More than one device is connected.", "Set ANDROID_SERIAL to the terminal under test.", devices=devices)
        else:
            self.serial = devices[0]

    def run(self, args, device=True, binary=False, check=False):
        cmd = [self.path] + (["-s", self.serial] if device else []) + args
        r = subprocess.run(cmd, capture_output=True, timeout=30)
        if check and r.returncode != 0:
            raise Fail(6, f"adb {' '.join(args)} failed: {r.stderr.decode(errors='replace').strip()}")
        return r.stdout if binary else r.stdout.decode(errors="replace")

    def shell(self, command):
        return self.run(["shell", command]).replace("\r", "").strip()


def foreground_package(adb):
    out = adb.shell("dumpsys activity activities | grep -m1 ResumedActivity")
    m = re.search(r" ([A-Za-z0-9_.]+)/", out)
    return m.group(1) if m else None


def app_settings(adb, pkg):
    """The app's ECR settings from its shared preferences, or None when they can't be read (release build)."""
    xml = adb.run(["exec-out", "run-as", pkg, "cat", f"shared_prefs/{pkg}_preferences.xml"], binary=True).decode(errors="replace")
    if "<map" not in xml:
        return None
    def pref(key):
        m = re.search(r'<string name="' + key + r'">([^<]*)</string>', xml)
        return m.group(1) if m else None
    return {
        "enabled": (pref("EDC_ENABLE_ECR") or "").lower() == "true",
        "mode": (pref("EDC_ECR_COM_MODE") or "").upper() or None,
        "format": pref("EDC_ECR_COM_MEDIUM"),
    }


def serial_candidates(adb_serial):
    """The terminal's USB serial ports on this machine, most likely first."""
    if sys.platform.startswith("linux"):
        mine, others = [], []
        for tty in sorted(glob.glob("/sys/class/tty/ttyACM*"), key=lambda p: int(re.sub(r"\D", "", p) or 0)):
            iface = os.path.realpath(os.path.join(tty, "device"))
            try:
                with open(os.path.join(iface, "..", "serial")) as f:
                    usb_serial = f.read().strip()
            except OSError:
                usb_serial = None
            dev = "/dev/" + os.path.basename(tty)
            (mine if adb_serial and usb_serial == adb_serial else others).append(dev)
        # Ports of another known device are never tried; unknown ones only if nothing matched.
        return mine or ([] if adb_serial else others)
    if sys.platform == "darwin":
        return sorted(glob.glob("/dev/cu.usbmodem*"))
    return []


def terminal_ip(adb):
    m = re.search(r"inet (\d+\.\d+\.\d+\.\d+)", adb.shell("ip -4 addr show wlan0"))
    return m.group(1) if m else None


# ---------- links ----------

class SerialLink:
    """The terminal's USB device port. The app reads it every 10 ms without framing, so each command
    must go in one write, and nothing else may be sent until it has answered."""

    def __init__(self, path):
        import termios
        self.path, self.termios = path, termios
        try:
            self.fd = os.open(path, os.O_RDWR | os.O_NOCTTY | os.O_NONBLOCK)
        except PermissionError:
            raise Fail(6, f"No permission to open {path}.",
                       "On Linux add yourself to the port's group (usually dialout): sudo usermod -aG dialout $USER, then log in again.")
        except OSError as e:
            raise Fail(6, f"Can't open {path}: {e.strerror}.", "Another program (the desktop app's ECR Simulator?) may be using it.")
        a = termios.tcgetattr(self.fd)
        a[0] = a[1] = a[3] = 0
        a[2] = termios.CS8 | termios.CREAD | termios.CLOCAL
        a[4] = a[5] = termios.B9600
        termios.tcsetattr(self.fd, termios.TCSANOW, a)

    def describe(self):
        return {"via": "usb", "port": self.path}

    def send(self, text):
        self.termios.tcflush(self.fd, self.termios.TCIOFLUSH)
        os.write(self.fd, text.encode("ascii"))

    def read(self, timeout):
        try:
            return os.read(self.fd, 4096)
        except BlockingIOError:
            time.sleep(max(0.0, min(timeout, 0.05)))
            return b""

    def close(self):
        os.close(self.fd)


class TcpLink:
    """The app as a TCP server on port 5555: one newline-terminated command per connection, and its
    replies come back on the newest connection."""

    def __init__(self, host, port, via, cleanup=None):
        self.host, self.port, self.via, self.cleanup, self.sock = host, port, via, cleanup, None

    def describe(self):
        return {"via": self.via, "address": f"{self.host}:{self.port}"}

    def send(self, text):
        if self.sock:
            self.sock.close()
        try:
            self.sock = socket.create_connection((self.host, self.port), timeout=5)
        except OSError as e:
            raise Fail(6, f"Can't connect to the app's ECR port at {self.host}:{self.port}: {e}.",
                       "Check that the app's ECR mode is TCP_IP and the app is on its home screen.")
        self.sock.sendall((text + "\n").encode("ascii"))

    def read(self, timeout):
        self.sock.settimeout(max(timeout, 0.01))
        try:
            data = self.sock.recv(4096)
        except socket.timeout:
            return b""
        if data == b"":
            raise Fail(1, "The terminal closed the ECR connection.")
        return data

    def close(self):
        if self.sock:
            self.sock.close()
        if self.cleanup:
            self.cleanup()


def adb_forward(adb):
    out = adb.run(["forward", "tcp:0", f"tcp:{TCP_PORT}"], check=True).strip()
    if not out.isdigit():
        raise Fail(6, f"adb forward gave no port: {out!r}")
    local = int(out)
    return TcpLink("127.0.0.1", local, "adb", cleanup=lambda: adb.run(["forward", "--remove", f"tcp:{local}"]))


# ---------- protocol ----------

def amount_minor(text):
    try:
        value = decimal.Decimal(text.replace(",", ""))
    except decimal.InvalidOperation:
        raise Fail(2, f"Not an amount: {text!r}. Give it in major units, for example 10.00.")
    minor = value * 100
    if minor != minor.to_integral_value() or minor <= 0 or minor > 2147483647:
        raise Fail(2, f"Amount {text} must be above 0, at most 21474836.47, with at most two decimals.")
    return f"{int(minor):012d}"


def new_ref():
    return time.strftime("%m%d%H%M%S")


def password():
    pwd = os.environ.get("ECR_PWD", "")
    if len(pwd) != 6:
        raise Fail(2, "ECR_PWD isn't set: this command needs the terminal's 6-character password.",
                   "The developer sets ECR_PWD in their own environment (for example the env section of ~/.claude/settings.json). "
                   "Settlement uses the settlement password; void and force reversal use the void password. Until then, run it on the terminal.")
    return pwd


def build(args):
    """The fixed-length command, and how to print it (passwords hidden)."""
    c = args.command
    if c == "status":
        return "CMDCHST#", "CMDCHST#"
    if c == "last":
        return "CMDLAST#", "CMDLAST#"
    if c == "sale":
        ref = args.ref or new_ref()
        if len(ref) != 10:
            raise Fail(2, f"The ECR reference must be exactly 10 characters, got {ref!r}.")
        cmd = f"CMDSALK{amount_minor(args.amount)}{ref}#"
        return cmd, cmd
    if c == "void":
        if not args.invoice.isdigit() or len(args.invoice) > 6:
            raise Fail(2, f"Invoice must be up to 6 digits, got {args.invoice!r}.")
        inv = args.invoice.zfill(6)
        return f"CMDVOID{inv}{password()}#", f"CMDVOID{inv}******#"
    if c == "settle":
        return f"CMDSETT{password()}#", "CMDSETT******#"
    if c == "force-reversal":
        return f"CMDFORE{password()}#", "CMDFORE******#"
    raise Fail(2, f"Unknown command {c}")


def parse_record(text):
    out, pos = {}, 0
    for name, width in RECORD:
        out[name] = text[pos:pos + width].strip()
        pos += width
    rc = out["responseCode"]
    out["meaning"] = RESPONSE_CODES.get(rc, f"host response code {rc}" if rc else "no response code")
    out["approved"] = rc == "00"
    if out["entryMode"] in ENTRY_MODES:
        out["entryMode"] = f"{out['entryMode']} ({ENTRY_MODES[out['entryMode']]})"
    out.pop("reserved")
    return out


def exchange(link, text, expect_record, wait):
    """Sends one command and reads the terminal's answer: ACK and maybe a result record, or a refusal."""
    link.send(text)
    buf, start, ack = "", time.time(), None
    deadline = start + 5
    while time.time() < deadline:
        buf += link.read(deadline - time.time()).decode("ascii", "replace")
        if ack is None and buf.startswith("ACK"):
            ack, buf = "ACK", buf[3:]
            if not expect_record:
                return ack, None
            say("ACK: the terminal accepted it" + (", waiting for the result" if expect_record else ""))
            deadline = time.time() + wait
        elif ack is None and buf.strip() in SHORT_CODES:
            # Short codes come alone; give a record a moment to follow (some apps send one after).
            time.sleep(0.3)
            more = link.read(0.3).decode("ascii", "replace")
            if not more:
                return buf.strip(), None
            buf += more
        if len(buf) >= RECORD_LEN:
            return ack, parse_record(buf[:RECORD_LEN])
    if ack is None and not buf:
        return None, None
    if ack and expect_record:
        raise Fail(1, f"The terminal accepted the command but sent no result within {wait} seconds.",
                   "The transaction may still be waiting for a card or a screen on the terminal.", ack=ack, partial=buf)
    return ack or buf.strip() or None, None


def status_check(link):
    """CMDCHST#: wakes the screen and resets the app's same-command check. True when the app is ready."""
    reply, _ = exchange(link, "CMDCHST#", expect_record=False, wait=0)
    if reply == "ERR":
        # The check wakes the screen, and a sleeping app often returns to its home screen a few
        # seconds later (seen on the IM30: menu in front while asleep, home screen 4 s after waking).
        say("status check: ERR (app not on its home screen); retrying once after it wakes")
        time.sleep(4)
        reply, _ = exchange(link, "CMDCHST#", expect_record=False, wait=0)
    return reply


# ---------- commands ----------

def detect(args):
    adb = Adb()
    model = adb.shell("getprop ro.product.model")
    pkg = args.package or foreground_package(adb)
    settings = app_settings(adb, pkg) if pkg else None
    problems, fixes = [], []
    if settings is None:
        problems.append("The app's ECR settings can't be read (not a debug build, or another app is in front).")
        fixes.append("Check the payment app's ECR settings on the terminal: ECR enabled, format Fixed_Length.")
    else:
        if not settings["enabled"]:
            problems.append("ECR is turned off in the app.")
            fixes.append("Turn ECR on in the payment app's ECR settings, then go back to its home screen.")
        if settings["format"] != "Fixed_Length":
            problems.append(f"The app's ECR format is {settings['format'] or 'not set (JSON by default)'}; this script speaks Fixed_Length only.")
            fixes.append("Set the ECR format (response type) to Fixed_Length in the payment app's ECR settings.")
    mode = (settings or {}).get("mode")
    ports = serial_candidates(adb.serial)
    via = args.via
    if via == "auto":
        if mode == "TCP_IP":
            via = "adb"
        elif mode == "USB" or mode is None:
            via = "usb" if os.name != "nt" else None
    if mode == "USB" and os.name == "nt":
        problems.append("The app's ECR mode is USB, which this script can't open on Windows.")
        fixes.append("Set the ECR mode to TCP_IP in the payment app; the script then reaches it through adb over the same cable.")
    if via == "usb" and not ports:
        problems.append("No USB serial port of this terminal was found on this machine.")
        fixes.append("Check the cable, or set the ECR mode to TCP_IP and use --via adb.")
    return 0 if not problems else 1, {
        "command": "detect",
        "usable": not problems,
        "terminal": {"serial": adb.serial, "model": model},
        "app": pkg,
        "settings": settings,
        "via": via,
        "serialPorts": ports if via == "usb" else None,
        "terminalIp": terminal_ip(adb) if via == "tcp" else None,
        # Void, settlement and force reversal need the terminal's password, which only the developer sets.
        "passwordSet": len(os.environ.get("ECR_PWD", "")) == 6,
        "problems": problems,
        "fixes": fixes,
        "note": "Settings changes take effect when the app's home screen shows again.",
    }


def open_link(args):
    """Opens the ECR link and returns it with the status check already done."""
    if args.via == "tcp":
        host = args.host
        if not host:
            host = terminal_ip(Adb())
            if not host:
                raise Fail(6, "The terminal has no Wi-Fi address; give --host or use --via adb.")
        link = TcpLink(host, TCP_PORT, "tcp")
        return link, status_check(link)
    if args.via == "usb" and args.port and os.name != "nt":
        link = SerialLink(args.port)
        reply = status_check(link)
        if not reply:
            link.close()
            raise Fail(1, f"The terminal didn't answer a status check on {args.port}.",
                       "Check that ECR is on, its mode is USB, and the payment app is open on its home screen.")
        return link, reply
    adb = Adb()
    via = args.via
    if via == "auto":
        pkg = args.package or foreground_package(adb)
        mode = (app_settings(adb, pkg) or {}).get("mode") if pkg else None
        via = "adb" if mode == "TCP_IP" or os.name == "nt" else "usb"
    if via == "adb":
        link = adb_forward(adb)
        try:
            return link, status_check(link)
        except Exception:
            link.close()
            raise
    ports = [args.port] if args.port else serial_candidates(adb.serial)
    if os.name == "nt":
        raise Fail(6, "USB serial isn't supported on Windows.", "Set the app's ECR mode to TCP_IP and use --via adb.")
    if not ports:
        raise Fail(6, "No USB serial port of this terminal was found.", "Give --port, or set the app's ECR mode to TCP_IP and use --via adb.")
    tried = []
    for port in ports:
        link = SerialLink(port)
        reply = status_check(link)
        if reply:
            return link, reply
        link.close()
        tried.append(port)
    raise Fail(1, "The terminal didn't answer a status check on " + ", ".join(tried) + ".",
               "Check that ECR is on, its mode is USB, and the payment app is open on its home screen.", tried=tried)


def run_command(args):
    text, shown = build(args)
    link, reply = open_link(args)
    try:
        result = {"command": args.command, "transport": link.describe(), "statusCheck": reply}
        if reply != "ACK":
            raise Fail(1, "The terminal refused the status check: " + (REFUSALS.get(reply, reply or "no answer")),
                       "Finish or cancel whatever is on the terminal's screen so it shows the app's home screen, then try again.",
                       **result)
        say("status check: ACK")
        if args.command == "status":
            result.update(ok=True)
            return 0, result
        time.sleep(1.5)  # the screen wakes and the home screen resumes
        say(f"sending {shown}")
        if args.command == "sale":
            say("tap, insert or swipe the card on the terminal now")
        ack, record = exchange(link, text, expect_record=True, wait=args.wait)
        result.update(sent=shown, reply=ack)
        if record is None:
            reason = REFUSALS.get(ack, f"it answered {ack!r}" if ack else "no answer at all")
            raise Fail(1, f"The terminal didn't run it: {reason}", None, **result)
        result.update(ok=True, result=record)
        if record["responseCode"] == "E2":
            result["hint"] = "Use a new --ref; every sale needs its own ECR reference."
        return 0, result
    finally:
        link.close()


def main(argv=None):
    p = argparse.ArgumentParser(prog="ecr", description="Start transactions on a POS terminal over its payment app's ECR interface.")
    p.add_argument("command", choices=["detect", "status", "sale", "void", "settle", "force-reversal", "last"])
    p.add_argument("value", nargs="?", help="sale: the amount in major units; void: the invoice number")
    p.add_argument("--ref", help="sale: the 10-character ECR reference (default: from the time, MMDDhhmmss)")
    p.add_argument("--via", choices=["auto", "usb", "adb", "tcp"], default="auto")
    p.add_argument("--port", help="usb: the serial port, e.g. /dev/ttyACM0")
    p.add_argument("--host", help="tcp: the terminal's IP address")
    p.add_argument("--wait", type=int, default=120, help="seconds to wait for the result (default 120)")
    p.add_argument("--package", help="the payment app (default: the app in the foreground)")
    args = p.parse_args(argv)
    if args.command == "sale":
        if not args.value:
            p.error("sale needs an amount, e.g. ecr sale 10.00")
        args.amount = args.value
    if args.command == "void":
        if not args.value:
            p.error("void needs the invoice number")
        args.invoice = args.value
    try:
        code, out = detect(args) if args.command == "detect" else run_command(args)
    except Fail as f:
        code, out = f.code, {"command": args.command, "ok": False, **f.extra, "problem": f.problem, **({"hint": f.hint} if f.hint else {})}
    except subprocess.TimeoutExpired:
        code, out = 4, {"command": args.command, "ok": False, "problem": "adb didn't answer within 30 seconds."}
    print(json.dumps(out, indent=2))
    return code


if __name__ == "__main__":
    sys.exit(main())
