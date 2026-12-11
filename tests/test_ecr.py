"""Tests for plugins/pos-test-host/scripts/ecr.py against fake terminals: a pty pair stands in for the
USB serial port, a local TCP server for the app's port 5555. Run: python3 -m unittest discover tests"""
import io
import json
import os
import socket
import sys
import threading
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "plugins", "pos-test-host", "scripts"))
import ecr  # noqa: E402

# A real record from the SBC app (IM30, TID 56160471): a 1.00 sale that couldn't reach the host.
E6_RECORD = (
    "000054" "000007" "56160471" "000000003049475" "SAMPAT" "      " "E6" "            "
    "546774******2801    " "UnionPay    " "****" "07" "      " + " " * 30 + "000000000100" "1211121215" "      "
)


def record(rc="00", amount="000000001000", ref="1211142906", auth="847691"):
    r = ("000056" "000007" "56160471" "000000003049475" "SAMPAT" + auth + rc + "349656991968"
         "546774******2801    " "MASTERCARD  " "****" "07" "      " + "TEST CARD".ljust(30) + amount + ref + "      ")
    assert len(r) == ecr.RECORD_LEN
    return r


def behaviour(**over):
    """How the fake terminal answers each command: a list of chunks to send, with optional delays."""
    b = {"CMDCHST#": ["ACK"], "SALE": ["ACK", (0.2, record())], "CMDLAST#": ["ACK", record()]}
    b.update(over)
    return b


def answer(beh, cmd):
    if cmd.startswith("CMDSALK"):
        return beh.get("SALE", [])
    return beh.get(cmd, ["CNA"])


class FakeUsbTerminal(threading.Thread):
    def __init__(self, beh):
        super().__init__(daemon=True)
        self.master, slave = os.openpty()
        self.path = os.ttyname(slave)
        self.slave = slave
        self.beh, self.received, self.stop = beh, [], False

    def run(self):
        while not self.stop:
            try:
                data = os.read(self.master, 4096).decode()
            except OSError:
                return
            self.received.append(data)
            for chunk in answer(self.beh, data):
                if isinstance(chunk, tuple):
                    time.sleep(chunk[0])
                    chunk = chunk[1]
                os.write(self.master, chunk.encode())


class FakeTcpTerminal(threading.Thread):
    """Like the app's WifiConnector: reads one line per connection, answers on the newest one."""

    def __init__(self, beh):
        super().__init__(daemon=True)
        self.srv = socket.socket()
        self.srv.bind(("127.0.0.1", 0))
        self.srv.listen()
        self.port = self.srv.getsockname()[1]
        self.beh, self.received = beh, []

    def run(self):
        while True:
            try:
                conn, _ = self.srv.accept()
            except OSError:
                return
            line = conn.makefile().readline()
            self.received.append(line)
            for chunk in answer(self.beh, line.rstrip("\r\n")):
                if isinstance(chunk, tuple):
                    time.sleep(chunk[0])
                    chunk = chunk[1]
                conn.sendall(chunk.encode())


def run(argv):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        code = ecr.main(argv)
    return code, json.loads(out.getvalue())


class Encoding(unittest.TestCase):
    def args(self, *argv):
        a = ecr.argparse.Namespace(command=argv[0], ref=None, amount=None, invoice=None)
        if argv[0] == "sale":
            a.amount = argv[1]
            a.ref = argv[2] if len(argv) > 2 else None
        if argv[0] == "void":
            a.invoice = argv[1]
        return a

    def test_amounts_are_minor_units(self):
        self.assertEqual(ecr.amount_minor("1.00"), "000000000100")
        self.assertEqual(ecr.amount_minor("10"), "000000001000")
        self.assertEqual(ecr.amount_minor("1,234.5"), "000000123450")
        self.assertEqual(ecr.amount_minor("21474836.47"), "002147483647")
        for bad in ("0", "-1", "1.005", "21474836.48", "abc"):
            with self.assertRaises(ecr.Fail, msg=bad):
                ecr.amount_minor(bad)

    def test_commands(self):
        self.assertEqual(ecr.build(self.args("sale", "10.00", "REF0000001"))[0], "CMDSALK000000001000REF0000001#")
        self.assertEqual(len(ecr.build(self.args("sale", "1"))[0]), 30)
        self.assertEqual(ecr.build(self.args("status"))[0], "CMDCHST#")
        self.assertEqual(ecr.build(self.args("last"))[0], "CMDLAST#")
        os.environ["ECR_PWD"] = "123456"
        try:
            self.assertEqual(ecr.build(self.args("void", "56")), ("CMDVOID000056123456#", "CMDVOID000056******#"))
            self.assertEqual(ecr.build(self.args("settle")), ("CMDSETT123456#", "CMDSETT******#"))
            self.assertEqual(ecr.build(self.args("force-reversal"))[0], "CMDFORE123456#")
        finally:
            del os.environ["ECR_PWD"]
        with self.assertRaises(ecr.Fail):
            ecr.build(self.args("settle"))
        with self.assertRaises(ecr.Fail):
            ecr.build(self.args("sale", "1", "short"))

    def test_parses_a_real_record(self):
        self.assertEqual(len(E6_RECORD), ecr.RECORD_LEN)
        r = ecr.parse_record(E6_RECORD)
        self.assertEqual(r["tid"], "56160471")
        self.assertEqual(r["invoice"], "000054")
        self.assertEqual(r["responseCode"], "E6")
        self.assertFalse(r["approved"])
        self.assertIn("connect error", r["meaning"])
        self.assertEqual(r["amount"], "000000000100")
        self.assertEqual(r["ecrRef"], "1211121215")
        self.assertEqual(r["entryMode"], "07 (contactless)")


class OverUsb(unittest.TestCase):
    def start(self, **beh):
        t = FakeUsbTerminal(behaviour(**beh))
        t.start()
        self.addCleanup(lambda: (setattr(t, "stop", True), os.close(t.slave)))
        return t

    def test_sale_checks_status_first_and_returns_the_result(self):
        t = self.start()
        code, out = run(["sale", "10.00", "--ref", "1211142906", "--via", "usb", "--port", t.path, "--wait", "5"])
        self.assertEqual(code, 0, out)
        self.assertEqual(t.received, ["CMDCHST#", "CMDSALK0000000010001211142906#"])
        self.assertEqual(out["result"]["responseCode"], "00")
        self.assertTrue(out["result"]["approved"])
        self.assertEqual(out["transport"], {"via": "usb", "port": t.path})

    def test_a_record_sent_together_with_the_ack(self):
        t = self.start(SALE=["ACK" + record(rc="51")])
        code, out = run(["sale", "1", "--via", "usb", "--port", t.path, "--wait", "5"])
        self.assertEqual(code, 0, out)
        self.assertEqual(out["result"]["responseCode"], "51")
        self.assertEqual(out["result"]["meaning"], "host response code 51")

    def test_busy_terminal(self):
        t = self.start(SALE=["TB"])
        code, out = run(["sale", "1", "--via", "usb", "--port", t.path, "--wait", "5"])
        self.assertEqual(code, 1)
        self.assertIn("already running", out["problem"])

    def test_not_on_home_screen(self):
        t = self.start(**{"CMDCHST#": ["ERR"]})
        code, out = run(["last", "--via", "usb", "--port", t.path])
        self.assertEqual(code, 1)
        self.assertEqual(out["statusCheck"], "ERR")
        self.assertIn("home screen", out["hint"])
        # One retry after the screen wakes, then nothing else is sent.
        self.assertEqual(t.received, ["CMDCHST#", "CMDCHST#"])

    def test_status_retried_once_when_the_app_comes_back(self):
        replies = iter([["ERR"], ["ACK"]])
        t = self.start()
        t.beh["CMDCHST#"] = None
        orig = answer
        globals()["answer"] = lambda beh, cmd: next(replies) if cmd == "CMDCHST#" else orig(beh, cmd)
        self.addCleanup(globals().__setitem__, "answer", orig)
        code, out = run(["status", "--via", "usb", "--port", t.path])
        self.assertEqual((code, out["statusCheck"]), (0, "ACK"))

    def test_no_result_in_time(self):
        t = self.start(SALE=["ACK"])
        code, out = run(["sale", "1", "--via", "usb", "--port", t.path, "--wait", "1"])
        self.assertEqual(code, 1)
        self.assertIn("no result within 1 seconds", out["problem"])

    def test_status_only(self):
        t = self.start()
        code, out = run(["status", "--via", "usb", "--port", t.path])
        self.assertEqual((code, out["ok"], out["statusCheck"]), (0, True, "ACK"))


class OverTcp(unittest.TestCase):
    def start(self, **beh):
        t = FakeTcpTerminal(behaviour(**beh))
        t.start()
        self.addCleanup(t.srv.close)
        ecr.TCP_PORT, old = t.port, ecr.TCP_PORT
        self.addCleanup(setattr, ecr, "TCP_PORT", old)
        return t

    def test_one_line_per_connection(self):
        t = self.start(SALE=["ACK", (0.2, record(rc="E8"))])
        code, out = run(["sale", "1.00", "--via", "tcp", "--host", "127.0.0.1", "--wait", "5"])
        self.assertEqual(code, 0, out)
        self.assertEqual(t.received[0], "CMDCHST#\n")
        self.assertTrue(t.received[1].startswith("CMDSALK000000000100") and t.received[1].endswith("#\n"))
        self.assertEqual(out["result"]["responseCode"], "E8")
        self.assertIn("receive error", out["result"]["meaning"])

    def test_unreadable_command(self):
        self.start(**{"CMDLAST#": ["CNA"]})
        code, out = run(["last", "--via", "tcp", "--host", "127.0.0.1"])
        self.assertEqual(code, 1)
        self.assertIn("couldn't read the command", out["problem"])


if __name__ == "__main__":
    unittest.main()
