"""Asks the router of a home to let players in, "open_router" in world.json.

The ports lead to the computer where the world runs. They are asked for an hour at a time and again
before it is over, so a computer that was switched off leaves none of them open for long. An orderly
end closes them at once. Only the standard library, the same on Windows and Linux.
"""
import ipaddress
import re
import socket
import threading
import time
from urllib.parse import urljoin, urlsplit
from urllib.request import Request, urlopen
from xml.sax.saxutils import escape

HOLD_SECONDS = 3600
AGAIN_SECONDS = 1500
NAME = "Squad3"
SSDP = "239.255.255.250", 1900
WANTED = ("urn:schemas-upnp-org:device:InternetGatewayDevice:1", "urn:schemas-upnp-org:device:InternetGatewayDevice:2",
          "urn:schemas-upnp-org:service:WANIPConnection:1")
ONLY_FOR_GOOD, TAKEN = "725", "718"  # answers of routers


class RouterError(RuntimeError):
    """Nobody has answered, or the router has refused. "code" is its reason, if it gave one."""
    def __init__(self, text, code=None):
        super().__init__(text)
        self.code = code


def own_address():
    """Of the network card that leads to the internet. Connecting a UDP socket sends nothing."""
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
        probe.connect(("192.0.2.1", 9))
        return probe.getsockname()[0]


def service(description, base):
    """The address and the kind of the service that opens ports, from the router's description of itself."""
    for part in re.findall(r"<service>.*?</service>", description, re.S):
        kind = re.search(r"<serviceType>\s*(urn:[^<\s]*:WAN(?:IP|PPP)Connection:\d+)\s*<", part)
        control = re.search(r"<controlURL>\s*([^<\s]+)\s*<", part)
        if kind and control:
            return urljoin(base, control[1]), kind[1]
    return None


class Router:
    def __init__(self, control, kind, own):
        self.control, self.kind, self.own = control, kind, own
        self.hold = HOLD_SECONDS

    @classmethod
    def find(cls, seconds=3):
        try:
            own = own_address()
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as ask:
                ask.bind((own, 0))  # a computer can have more networks, such as those of virtual machines
                ask.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, socket.inet_aton(own))
                for wanted in WANTED:
                    ask.sendto(f'M-SEARCH * HTTP/1.1\r\nHOST: {SSDP[0]}:{SSDP[1]}\r\nMAN: "ssdp:discover"\r\n'
                               f"MX: 2\r\nST: {wanted}\r\n\r\n".encode("ascii"), SSDP)
                until, seen = time.monotonic() + seconds, set()
                while time.monotonic() < until:
                    ask.settimeout(max(0.05, until - time.monotonic()))
                    try:
                        answer, (sender, _) = ask.recvfrom(4096)
                    except TimeoutError:
                        break
                    where = re.search(rb"(?im)^location:\s*(http://\S+)", answer)
                    where = where and where[1].decode("ascii", "replace")
                    # Whoever answers may only speak for itself.
                    if not where or where in seen or urlsplit(where).hostname != sender:
                        continue
                    seen.add(where)
                    try:
                        with urlopen(where, timeout=5) as page:
                            found = service(page.read(1 << 20).decode("utf-8", "replace"), where)
                    except (OSError, ValueError):
                        continue
                    if found and urlsplit(found[0]).hostname == sender:
                        return cls(*found, own)
        except OSError as error:
            raise RouterError(f"the network does not answer ({error})") from None
        raise RouterError("no router here opens ports by itself. Switch UPnP on in it, or open the ports by hand")

    def _ask(self, action, **values):
        fields = "".join(f"<{name}>{escape(str(value))}</{name}>" for name, value in values.items())
        body = ('<?xml version="1.0"?><s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
                f'<u:{action} xmlns:u="{self.kind}">{fields}</u:{action}></s:Body></s:Envelope>')
        request = Request(self.control, body.encode("utf-8"),
                          {"Content-Type": 'text/xml; charset="utf-8"', "SOAPAction": f'"{self.kind}#{action}"'})
        try:
            with urlopen(request, timeout=10) as answer:
                return answer.read(1 << 16).decode("utf-8", "replace")
        except OSError as error:
            text = error.read(1 << 16).decode("utf-8", "replace") if hasattr(error, "read") else ""
            code = re.search(r"<errorCode>\s*(\d+)", text)
            raise RouterError(f"the router refused {action}" + (f", reason {code[1]}" if code else f" ({error})"),
                              code and code[1]) from None

    def address(self):
        """What the internet calls this router, or nothing if its provider hides it behind another one."""
        found = re.search(r"<NewExternalIPAddress>\s*([0-9.]+)", self._ask("GetExternalIPAddress"))
        try:
            return found[1] if found and ipaddress.ip_address(found[1]).is_global else None
        except ValueError:
            return None

    def open(self, port):
        wish = dict(NewRemoteHost="", NewExternalPort=port, NewProtocol="UDP", NewInternalPort=port,
                    NewInternalClient=self.own, NewEnabled=1, NewPortMappingDescription=NAME)
        try:
            self._ask("AddPortMapping", **wish, NewLeaseDuration=self.hold)
        except RouterError as error:
            if error.code == TAKEN:
                raise RouterError(f"port {port} of the router already leads to another computer", TAKEN) from None
            if error.code != ONLY_FOR_GOOD or not self.hold:
                raise
            self.hold = 0  # this one knows no time limit
            self._ask("AddPortMapping", **wish, NewLeaseDuration=0)

    def close(self, port):
        self._ask("DeletePortMapping", NewRemoteHost="", NewExternalPort=port, NewProtocol="UDP")


class Doors:
    """Keeps the ports of a world open while it runs. It has its own thread, the world never waits for a router."""
    def __init__(self, ports, find=Router.find, say=lambda text: print(text, flush=True)):
        self.ports, self.find, self.say = list(ports), find, say
        self.router, self.opened, self.told = None, set(), None
        self.ending = threading.Event()
        self.thread = threading.Thread(target=self._keep, name="router", daemon=True)

    def start(self):
        self.thread.start()
        return self

    def _tell(self, text):
        if text != self.told:  # not again every half an hour
            self.told = text
            self.say(text)

    def _open(self):
        try:
            self.router = self.router or self.find()
            for port in self.ports:
                if self.ending.is_set():
                    return True
                self.router.open(port)
                self.opened.add(port)
            address = self.router.address()
        except RouterError as error:
            self.router = None  # it may have another address when it is back
            self._tell(f"Friends cannot come in from the internet: {error}")
            return False
        first = self.ports[0]
        self._tell(f"The router lets players in, UDP {first}-{self.ports[-1]}. The address for friends is "
                   f"{address}{'' if first == 28780 else ':' + str(first)}" if address else
                   "The router has opened the ports, but its provider gives it no address of its own, so friends "
                   "from the internet cannot reach it. They need a VPN, or ask the provider for a public address")
        return True

    def _keep(self):
        while not self.ending.is_set():
            self.ending.wait(AGAIN_SECONDS if self._open() else 60)

    def end(self):
        """Closes only what has been opened here."""
        self.ending.set()
        self.thread.join(30)
        for port in sorted(self.opened):
            try:
                self.router.close(port)
            except (RouterError, AttributeError):
                self.say("The router did not close the ports" +
                         (", it does so within an hour" if not self.router or self.router.hold else ". Close them by hand"))
                return
        if self.opened:
            self.say("The router has closed the ports")
