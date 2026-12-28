"""Run only in the isolated MIPS guest's Wi-Fi peer namespace."""

import asyncio
import http.client
import json
import ssl
import socket
import struct
from pathlib import Path
from getpass import getpass

from tornado.httpclient import HTTPRequest
from tornado.websocket import websocket_connect

host = "192.168.3.1"
origin = "https://" + host
trust = ssl.create_default_context(cafile="/etc/omegapi-web/cert.pem")
headers = {"Content-Type": "application/json", "Origin": origin, "X-Omega": "console"}


def request(method, path, body=None, status=200):
    print("Web test", method, path, flush=True)
    c = http.client.HTTPSConnection(host, context=trust, timeout=80)
    try:
        c.request(method, path, body, headers=headers)
        r = c.getresponse()
        data = r.read()
        if r.status != status and path == "/api/wifi" and r.status == 400:
            # Only a fixed category goes to the CI log, never a response body.
            message = json.loads(data).get("error", "")
            label = next(
                (
                    name
                    for name in (
                        "busy",
                        "timed out",
                        "same address",
                        "blocked",
                        "missing",
                        "driver",
                        "unavailable",
                    )
                    if name in message.lower()
                ),
                "other",
            )
            raise AssertionError(f"Wi-Fi operation failed ({label})")
        assert r.status == status, (path, r.status)
        if path == "/api/login" and status == 200:
            cookie = r.getheader("Set-Cookie")
            assert all(x in cookie for x in ("Secure", "HttpOnly", "SameSite=Strict"))
            headers["Cookie"] = cookie.split(";", 1)[0]
        if path == "/api/logout":
            assert "max-age=0" in r.getheader("Set-Cookie").lower()
        return data
    finally:
        c.close()


def api(name, status=200, **kw):
    return json.loads(request("POST", "/api/" + name, json.dumps(kw), status))


def discovery():
    # A legacy unicast response lets the isolated client check the A record
    # without adding an mDNS service to the client's network namespace.
    labels = Path("/run/omegapi/mdns").read_bytes().strip().split(b".")
    name = b"".join(bytes([len(label)]) + label for label in labels) + b"\0"
    query = struct.pack("!6H", 42, 0, 1, 0, 0, 0) + name + struct.pack("!2H", 1, 1)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(4)
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as route:
            route.connect((host, 5353))
            address = socket.inet_aton(route.getsockname()[0])
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_IF, address)
        sock.setsockopt(socket.IPPROTO_IP, socket.IP_MULTICAST_TTL, 255)
        for _ in range(3):
            sock.sendto(query, ("224.0.0.251", 5353))
            try:
                response, sender = sock.recvfrom(1500)
            except TimeoutError:
                continue
            if (
                sender == (host, 5353)
                and response[:2] == query[:2]
                and socket.inet_aton(host) in response
                and name in response.lower()
            ):
                print("mDNS discovery passed", flush=True)
                return
    raise AssertionError("No mDNS response for the Omega AP")


async def terminal(key):
    req = HTTPRequest(
        "wss://" + host + "/terminal",
        headers={"Origin": origin, "Cookie": headers["Cookie"]},
        ssl_options=trust,
        request_timeout=70,
        connect_timeout=70,
    )
    print("Opening terminal", flush=True)
    conn = await websocket_connect(req)
    try:

        async def expect(mark):
            print("Terminal prompt", mark, flush=True)
            data = b""
            while mark not in data:
                part = await asyncio.wait_for(conn.read_message(), 80)
                if not isinstance(part, bytes):
                    raise RuntimeError("Terminal ended")
                data = (data + part)[-16384:]

        await conn.write_message("[25,88]")
        await expect(b"login:")
        await conn.write_message(b"root\r", binary=True)
        await expect(b"Password:")
        await conn.write_message(key.encode() + b"\r", binary=True)
        await expect(b"root@omegapi:")
        await conn.write_message(
            b"test -t 0 && test $(id -u) = 0 && echo PTY-'VERIFIED'\r", binary=True
        )
        await expect(b"PTY-VERIFIED")
        await conn.write_message(b"exit\r", binary=True)
    finally:
        conn.close()


def main():
    key = getpass("Guest web password: ")
    print("WEB-REQUESTS", flush=True)
    discovery()
    c = http.client.HTTPConnection(host, timeout=45)
    c.request("GET", "/")
    assert c.getresponse().getheader("Location") == origin + "/OnionOS/"
    c.close()
    assert b"OmegaPI Console" in request("GET", "/OnionOS/")
    assert b"Terminal" in request("GET", "/OnionOS/apps.json")
    api("session", 401)
    api("login", user="root", password=key)
    board = api("status")
    assert board["debian"].startswith("12.")
    assert "terminal" in board["desktop"]["installed"]
    assert board["ethernet"]["mode"] == "off" and not board["usb"]
    clock = api("settings", mode="clock")
    assert clock["available"] and clock["running"] and clock["enabled"]
    assert isinstance(clock["synchronized"], bool)
    assert (
        "gps" not in api("desktop", mode="remove", app="gps", confirm=True)["installed"]
    )
    assert "gps" not in api("status")["desktop"]["installed"]
    assert "gps" in api("desktop", mode="install", app="gps", confirm=True)["installed"]
    assert api("desktop", mode="finish", confirm=True)["setup"]
    assert "Asia/Ho_Chi_Minh" in api("settings", mode="zones")["zones"]
    assert "thermometers" in api("ports")
    api("camera", 400)
    assert api("wifi", action="status")["ap"].startswith("Omega-")
    overview = api("wifi", action="overview")
    assert overview["status"]["ap"].startswith("Omega-")
    assert overview["ap"]["results"][0]["ssid"] == overview["status"]["ap"]
    assert isinstance(api("wifi", action="scan")["results"], list)
    assert api("wifi", action="status")["ap"] == overview["status"]["ap"]
    assert 14 in api("hardware")["pins"]
    api("mkdir", path="hello")
    rev = api("save", path="hello/demo", text="Bookworm")["revision"]
    assert api("read", path="hello/demo")["text"] == "Bookworm"
    api("save", path="hello/demo", text="Omega", revision=rev)
    assert (
        request("POST", "/api/download", json.dumps({"path": "hello/demo"})) == b"Omega"
    )
    api("delete", path="hello/demo")
    api("delete", path="hello")
    asyncio.run(terminal(key))
    api("logout")
    api("session", 401)
    print("CONSOLE-PASS", flush=True)


if __name__ == "__main__":
    main()
