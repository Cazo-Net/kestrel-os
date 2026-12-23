#!/usr/bin/python3
"""The gate lets a page reach the internet and nothing else. Runs anywhere, on this computer's own loopback."""
import asyncio
import importlib.machinery
import importlib.util
import ipaddress
import os
import sys
import tempfile
import unittest

sys.dont_write_bytecode = True
here = os.path.dirname(os.path.realpath(__file__))
loader = importlib.machinery.SourceFileLoader("gate", os.path.join(here, "../includes/usr/lib/valcon-sandbox/gate"))
gate = importlib.util.module_from_spec(importlib.util.spec_from_loader("gate", loader))
loader.exec_module(gate)

NAMES = {"news.example": ["93.184.215.15"], "inside.example": ["192.168.77.1"], "both.example": ["93.184.215.15", "127.0.0.1"]}


class Addresses(unittest.TestCase):
    def test_public(self):
        for a in ("93.184.215.15", "1.1.1.1", "2606:4700:4700::1111"):
            self.assertTrue(gate.public(a), a)

    def test_not_public(self):
        for a in ("127.0.0.1", "0.0.0.0", "10.1.2.3", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "224.0.0.1", "255.255.255.255", "240.0.0.1", "::1", "::",
                  "fe80::1%eth0", "fc00::1", "ff02::1", "::ffff:192.168.1.1", "::192.168.1.1", "64:ff9b::c0a8:101", "64:ff9b:1::1", "2002:c0a8:101::1", "2001:0:c0a8:101::1"):
            self.assertFalse(gate.public(a), a)


    def test_own(self):
        self.assertTrue(gate.own("127.0.0.1"))
        self.assertFalse(gate.own("8.8.8.8"))

    def test_routes(self):
        for network in gate.near():
            self.assertGreater(network.prefixlen, 1)


class Requests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = self.folder.name + "/gate"
        self.connected, self.got = [], b""
        self.server = await asyncio.start_unix_server(gate.serve, self.path, limit=65536)

        async def site(reader, writer):
            self.got = await reader.readuntil(b"\r\n\r\n")
            writer.write(b"HTTP/1.1 200 OK\r\nContent-Length: 5\r\n\r\nhello")
            writer.close()
        self.site = await asyncio.start_server(site, "127.0.0.1", 0)
        self.real = asyncio.open_connection

        async def connect(address, port):
            self.connected.append((address, port))
            return await self.real("127.0.0.1", self.site.sockets[0].getsockname()[1])
        asyncio.open_connection = connect
        gate.near = lambda: [ipaddress.ip_network("8.8.4.0/24"), ipaddress.ip_network("2a00:1450::/64")]

        async def look_up(host, port, **_):
            return [(0, 0, 0, "", (a, port)) for a in NAMES.get(host, [host])]
        asyncio.get_running_loop().getaddrinfo = look_up

    async def asyncTearDown(self):
        asyncio.open_connection = self.real
        self.server.close()
        self.site.close()
        self.folder.cleanup()

    async def ask(self, text):
        reader, writer = await asyncio.open_unix_connection(self.path)
        writer.write(text.replace("\n", "\r\n").encode())
        writer.write_eof()
        answer = await asyncio.wait_for(reader.read(), 5)
        writer.close()
        return answer.decode()

    async def test_page(self):
        answer = await self.ask("GET http://news.example/a?b HTTP/1.1\nHost: news.example\nProxy-Connection: keep-alive\n\n")
        self.assertIn("hello", answer)
        self.assertEqual(self.connected, [("93.184.215.15", 80)])
        self.assertTrue(self.got.startswith(b"GET /a?b HTTP/1.1\r\n"))
        self.assertIn(b"Connection: close", self.got)
        self.assertNotIn(b"Proxy-", self.got)

    async def test_tunnel(self):
        answer = await self.ask("CONNECT news.example:443 HTTP/1.1\n\nGET / HTTP/1.1\n\n")
        self.assertTrue(answer.startswith("HTTP/1.1 200 OK\r\n\r\n"))
        self.assertIn("hello", answer)
        self.assertEqual(self.connected, [("93.184.215.15", 443)])

    async def test_refused(self):
        for target in ("inside.example:443", "both.example:443", "127.0.0.1:443", "8.8.4.4:443", "[2a00:1450::5]:443", "[::1]:443", "news.example:22", "news.example:25", "169.254.169.254:80", "news.example:99999", "user@inside.example:443"):
            self.assertIn("403", await self.ask(f"CONNECT {target} HTTP/1.1\n\n"), target)
        for target in ("http://inside.example/", "http://news.example@inside.example/", "ftp://news.example/", "/", "http:///", "http://127.0.0.1:631/"):
            self.assertIn("403", await self.ask(f"GET {target} HTTP/1.1\n\n"), target)
        self.assertIn("403", await self.ask("nonsense\n\n"))
        self.assertEqual(self.connected, [])


if __name__ == "__main__":
    unittest.main()
