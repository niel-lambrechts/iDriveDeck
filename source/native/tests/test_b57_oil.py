"""Replay de-identified G02 oil replies through the actual HSFZ workers."""
from pathlib import Path
import socketserver
import struct
import subprocess
import threading
import time
import unittest

from test_transport import exact, frame
from udp_test_socket import telemetry_socket

BUILD = Path(__file__).resolve().parents[1] / "build"
PID, IDENT, OIL = "f412015c", "f41222f150", "f412224517"


class Gateway(socketserver.BaseRequestHandler):
    def handle(self):
        self.request.settimeout(3)
        try:
            while True:
                size, control = struct.unpack(">IH", exact(self.request, 6))
                key = exact(self.request, size).hex()
                if control != 1:
                    raise ValueError(control)
                if key == "f4120105":
                    response = "12f4410588"
                elif key == "f41822da12":
                    response = "18f462da120058"  # synthetic transmission control
                else:
                    self.server.reads.append(key)
                    response = "12f4" + next(self.server.replies)
                self.request.sendall(frame(1, bytes.fromhex(response)))
        except (EOFError, ConnectionResetError, BrokenPipeError):
            pass
        except Exception as exc:
            self.server.errors.append(exc)


class OilTest(unittest.TestCase):
    def replay(self, replies, boost=False, enabled=True, diesel=True):
        with socketserver.TCPServer(("127.0.0.1", 0), Gateway) as server, telemetry_socket() as udp:
            server.reads, server.errors, server.replies = [], [], iter(replies)
            args = [str(BUILD / ("boost-deck" if boost else "warmdeck-collector")),
                    "--host", "127.0.0.1", "--port", str(server.server_address[1]),
                    "--udp-port", str(udp.getsockname()[1])]
            if enabled:
                args.append("--b57-oil")
            if boost:
                args.extend(["--signals", "512", "--session"])  # BD_OIL_TEMP only
                if diesel:
                    args.append("--diesel")
            thread = threading.Thread(target=server.serve_forever, args=(.05,), daemon=True)
            thread.start()
            samples = []
            udp.settimeout(3)
            try:
                with subprocess.Popen(args, stderr=subprocess.PIPE) as worker:
                    try:
                        deadline = time.monotonic() + 12
                        while time.monotonic() < deadline:
                            packet = udp.recv(2048)
                            if server.errors:
                                raise server.errors[0]
                            if boost:
                                fields = packet.split()
                                self.assertEqual(fields[0], b"NBG8")
                                valid = int(fields[3]) & 512
                                value = float(fields[5 + 2 * 9])
                                if not valid:
                                    continue
                            else:
                                valid, coolant, trans, value, water, fluid = struct.unpack("=3Q3d", packet)
                                self.assertTrue(coolant and trans, (server.reads, packet.hex()))
                                self.assertEqual((water, fluid), (96, 40))
                            samples.append(round(value, 2) if valid else None)
                            if boost or len(samples) == len(replies):
                                break
                        else:
                            self.fail(str(server.reads))
                    finally:
                        worker.terminate()
                        _, err = worker.communicate(timeout=4)
                    self.assertEqual(worker.returncode, 0, err)
            finally:
                server.shutdown()
                thread.join()
            self.assertEqual(server.errors, [])
            return server.reads, samples

    def test_warmdeck(self):
        replies = ["7f0112", "62f1500f1fe8", "6245174ce0", "6245174844",
                   "62451748", "624517ffff", "7f2231"]
        self.assertEqual(self.replay(replies),
                         ([PID, IDENT] + [OIL]*5, [None, None, 96.8, 85, None, None, None]))

    def test_profile_and_rejection_guards(self):
        self.assertEqual(self.replay(["7f0112", "62f1500f1fe9", "415c80"]),
                         ([PID, IDENT, PID], [None, None, 88]))
        self.assertEqual(self.replay(["7f0112", "62f1500f1fe800", "415c80"]),
                         ([PID, IDENT, PID], [None, None, 88]))
        self.assertEqual(self.replay(["7f0131", "415c80"]), ([PID, PID], [None, 88]))
        self.assertEqual(self.replay(["7f0112", "415c80"], enabled=False), ([PID, PID], [None, 88]))

    def test_boostdeck(self):
        self.assertEqual(self.replay(["7f0112", "62f1500f1fe8", "6245174ce0"], boost=True),
                         ([PID, IDENT, OIL], [96.8]))
        self.assertEqual(self.replay(["415c80"], boost=True), ([PID], [88]))
        self.assertEqual(self.replay(["415c80"], boost=True, diesel=False), ([PID], [88]))


if __name__ == "__main__":
    unittest.main()
