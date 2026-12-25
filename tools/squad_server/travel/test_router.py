"""Opening ports, against a router made here."""
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
import re
import sys
import threading
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from travel.router import AGAIN_SECONDS, HOLD_SECONDS, Doors, Router, RouterError, service

KIND = "urn:schemas-upnp-org:service:WANIPConnection:1"
DESCRIPTION = f"""<root><device><serviceList>
<service><serviceType>urn:schemas-upnp-org:service:Layer3Forwarding:1</serviceType><controlURL>/other</controlURL></service>
</serviceList><deviceList><device><serviceList><service>
<serviceType>{KIND}</serviceType><serviceId>x</serviceId><controlURL>/control</controlURL>
</service></serviceList></device></deviceList></device></root>"""


class Fake(BaseHTTPRequestHandler):
    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"])).decode()
        action = self.headers["SOAPAction"].strip('"').partition("#")[2]
        values = dict(re.findall(r"<(New\w+)>([^<]*)</", body))
        code, answer = self.server.answer(action, values)
        self.send_response(500 if code else 200)
        self.end_headers()
        self.wfile.write((f"<errorCode>{code}</errorCode>" if code else answer).encode())

    def log_message(self, *_): pass


class RouterTest(unittest.TestCase):
    def setUp(self):
        self.web = HTTPServer(("127.0.0.1", 0), Fake)
        self.web.answer = self.answer
        threading.Thread(target=self.web.serve_forever, daemon=True).start()
        self.addCleanup(self.web.server_close)
        self.addCleanup(self.web.shutdown)
        self.table, self.forever, self.outer = {}, False, "8.8.4.4"
        base = f"http://127.0.0.1:{self.web.server_port}/"
        self.router = Router(base + "control", KIND, "192.168.0.7")
        self.said = []

    def answer(self, action, values):
        if action == "GetExternalIPAddress":
            return None, f"<NewExternalIPAddress>{self.outer}</NewExternalIPAddress>"
        port = int(values["NewExternalPort"])
        if action == "DeletePortMapping":
            return (None, "") if self.table.pop(port, None) else (714, "")
        if self.table.get(port, ("192.168.0.7",))[0] != values["NewInternalClient"]:
            return 718, ""
        if self.forever and values["NewLeaseDuration"] != "0":
            return 725, ""
        self.table[port] = values["NewInternalClient"], values["NewProtocol"], int(values["NewLeaseDuration"])
        return None, ""

    def doors(self, ports, find=None):
        return Doors(ports, find or (lambda: self.router), self.said.append)

    def test_finds_the_service_in_a_description(self):
        self.assertEqual(service(DESCRIPTION, "http://10.0.0.1:80/a/b.xml"), ("http://10.0.0.1:80/control", KIND))
        self.assertIsNone(service("<root/>", "http://10.0.0.1/"))

    def test_opens_for_an_hour_and_closes(self):
        doors = self.doors(range(28780, 28783))
        self.assertTrue(doors._open())
        self.assertEqual(self.table, {port: ("192.168.0.7", "UDP", HOLD_SECONDS) for port in (28780, 28781, 28782)})
        self.assertLess(2 * AGAIN_SECONDS, HOLD_SECONDS)  # one lost renewal does no harm
        self.assertTrue(doors._open())
        self.assertEqual(len(self.said), 1)
        self.assertIn("8.8.4.4", self.said[0])
        doors.thread.start()
        doors.end()
        self.assertEqual(self.table, {})

    def test_router_without_a_time_limit(self):
        self.forever = True
        self.router.open(28780)
        self.assertEqual(self.table[28780][2], 0)

    def test_leaves_the_door_of_another_computer(self):
        self.table[28781] = "192.168.0.9", "UDP", 0
        doors = self.doors(range(28780, 28783))
        self.assertFalse(doors._open())
        self.assertIn("another computer", self.said[0])
        doors.router = self.router
        doors.thread.start()
        doors.end()
        self.assertEqual(self.table, {28781: ("192.168.0.9", "UDP", 0)})

    def test_provider_without_an_own_address(self):
        self.outer = "100.70.1.2"
        self.assertTrue(self.doors([28780])._open())
        self.assertIn("VPN", self.said[0])

    def test_no_router_is_told_once(self):
        def find(): raise RouterError("nobody")
        doors = self.doors([28780], find)
        self.assertFalse(doors._open())
        self.assertFalse(doors._open())
        self.assertEqual(len(self.said), 1)


if __name__ == "__main__":
    unittest.main()
