#!/usr/bin/python3
"""Tests of downloads that are cut off: python3 test_download.py

A small server on this computer hands out one file and breaks off where a test tells it to. Nothing comes from the internet, and no
test waits for real: the time that a download waits passes on a clock of the test.
"""
import errno
import fcntl
import hashlib
import http.server
import os
import pathlib
import re
import socket
import ssl
import struct
import sys
import tempfile
import termios
import threading
import time
import unittest
import urllib.error
import urllib.request
from unittest import mock

LIB = pathlib.Path(__file__).resolve().parents[1] / "includes/usr/lib/valcon-apps"
sys.path.insert(0, str(LIB if LIB.is_dir() else "/usr/lib/valcon-apps"))

from valcon_apps import addon
from valcon_apps.addon import Problem

DATA = hashlib.sha256(b"a file").digest() * 100_000   # 3.2 MB, so it comes in several pieces
OTHER = DATA[::-1]
CUT = "The download was cut off. Check your connection and try again."
NOT_THERE = "This download is not available at the moment. Try again later."
NO_NETWORK = "The download could not start. Is this computer connected to the internet?"
NO_ROOM = "The download could not be saved. Is the disk full?"


class Site(http.server.BaseHTTPRequestHandler):
    """Hands out the file of the test, whole or from the byte that is asked for.

    For each request it takes the next entry of the server's plan: ("cut", N) and ("reset", N) send N bytes and end there, ("status", N)
    answers with that status, and a function answers in its own way. Without an entry it sends all that was asked for.
    A server that is careless hands out the rest of the file it has now, whichever file the rest was asked of.
    """
    protocol_version = "HTTP/1.1"

    def log_message(self, *words):
        pass

    def do_GET(self):
        site = self.server
        site.asked.append((self.headers["Range"], self.headers["If-Range"]))
        step = site.plan.pop(0) if site.plan else ("all", None)
        if callable(step):
            step(self)
        else:
            self.answer(*step)

    def answer(self, how, number):
        site, first = self.server, 0
        if how == "status":
            self.send_response(number)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        wanted = re.fullmatch(r"bytes=(\d+)-", self.headers["Range"] or "")
        if site.parts and wanted and (site.careless or self.headers["If-Range"] in (None, site.tag, site.date)):
            first = int(wanted[1])
        data = site.data[first:]
        self.send_response(206 if first else 200)
        if first:
            self.send_header("Content-Range", f"bytes {first}-{len(site.data) - 1}/{len(site.data)}")
        self.send_header("Content-Length", str(len(data)))
        for name, value in (("ETag", site.tag), ("Last-Modified", site.date)):
            if value:
                self.send_header(name, value)
        self.end_headers()
        self.wfile.write(data if how == "all" else data[:number])
        if how != "all":
            self.close_connection = True
            if how == "reset":   # as when the line is pulled: nothing says that this was the end
                end = time.monotonic() + 10   # first all of it has arrived there, so that a test knows how much came before the line went
                while struct.unpack("i", fcntl.ioctl(self.connection, termios.TIOCOUTQ, bytes(4)))[0] and time.monotonic() < end:
                    time.sleep(.001)
                self.connection.setsockopt(socket.SOL_SOCKET, socket.SO_LINGER, struct.pack("ii", 1, 0))
                self.connection.close()


class Server(http.server.ThreadingHTTPServer):
    def handle_error(self, request, address):   # a download that hangs up early is a part of these tests
        pass


class Clock:
    """Stands in for the module time in the downloads. Its time passes only while a download waits."""

    def __init__(self):
        self.now, self.waits = 1000.0, []

    def monotonic(self):
        return self.now

    def sleep(self, seconds):
        self.waits.append(seconds)
        self.now += seconds


class TestDownload(unittest.TestCase):
    def setUp(self):
        self.site = Server(("127.0.0.1", 0), Site)
        self.site.data, self.site.tag, self.site.date, self.site.parts, self.site.plan, self.site.asked = DATA, '"one"', None, True, [], []
        self.site.careless = False
        threading.Thread(target=self.site.serve_forever, args=(.01,), daemon=True).start()
        self.addCleanup(self.site.server_close)
        self.addCleanup(self.site.shutdown)
        self.file = pathlib.Path(self.enterContext(tempfile.TemporaryDirectory()), "file")
        self.clock, self.said, self.shares, self.waited = Clock(), [], [], []
        self.enterContext(mock.patch.dict(os.environ, no_proxy="127.0.0.1"))
        self.enterContext(mock.patch.object(addon, "time", self.clock))
        self.enterContext(mock.patch.object(addon, "say", self.said.append))
        self.enterContext(mock.patch.object(addon, "_told", ()))   # as after show_progress(): what the user reads is said in lines with "%%"
        self.enterContext(addon.telling(lambda share: self.shares.append(share) or self.waited.append(addon.waiting())))

    def get(self, checksum=hashlib.sha256(DATA).hexdigest()):
        for told in (self.site.asked, self.clock.waits, self.said, self.shares, self.waited):
            told.clear()
        try:
            addon.download(f"http://127.0.0.1:{self.site.server_port}/file", checksum, self.file)
        finally:
            self.assertFalse(addon.waiting())   # however it ended
        return self.file.read_bytes()

    def fails(self, checksum=hashlib.sha256(DATA).hexdigest()):
        with self.assertRaises(Problem) as told:
            self.get(checksum)
        return str(told.exception)

    def read(self):
        """What the user is told meanwhile."""
        return [line.split(" ", 2)[2] for line in self.said if line.startswith("%% ")]

    def test_a_whole_file(self):
        self.assertEqual(self.get(), DATA)
        self.assertEqual((self.site.asked, self.clock.waits, set(self.read())), ([(None, None)], [], {"Downloading"}))
        self.assertEqual((self.shares, self.shares[-1]), (sorted(self.shares), 1))

    def test_it_goes_on_where_it_stopped(self):
        self.site.plan = [("cut", 1_000_000), ("cut", 500_000)]
        self.assertEqual(self.get(), DATA)   # and the checksum was right, although it was counted over three parts
        self.assertEqual(self.site.asked, [(None, None), ("bytes=1000000-", None), ("bytes=1500000-", None)])
        self.assertEqual(self.clock.waits, [])   # each try brought something, so the next one followed at once
        self.assertEqual((set(self.read()), self.shares, self.shares[-1]), ({"Downloading"}, sorted(self.shares), 1))   # the user noticed nothing
        self.assertEqual(sum("closed early" in line for line in self.said), 2)   # the log has it

    def test_a_line_that_is_pulled(self):
        self.site.plan = [("reset", 1_000_000)]
        self.assertEqual(self.get(), DATA)
        self.assertEqual(self.site.asked, [(None, None), ("bytes=1000000-", None)])   # all that came before is kept, to the last byte

    def test_a_line_that_never_holds_for_long(self):
        """It is pulled again and again, each time before much has come. The download still gets further with each try, and so it ends."""
        self.site.plan = [("reset", 300_000)] * 10
        self.assertEqual(self.get(), DATA)
        self.assertEqual(self.site.asked, [(f"bytes={300_000 * tries}-" if tries else None, None) for tries in range(11)])
        self.assertEqual((self.clock.waits, set(self.read()), self.shares, self.shares[-1]), ([], {"Downloading"}, sorted(self.shares), 1))
        self.site.plan = [("reset", 1)] * 40   # and where each try brings a single byte, that byte is kept too
        self.assertEqual(self.get(), DATA)
        self.assertEqual((self.site.asked[40], self.clock.waits), (("bytes=40-", None), []))

    def test_how_often_it_says_how_far_it_is(self):
        """Often enough for a bar that moves on a slow line too, and not for each of the many small pieces that come."""
        with mock.patch.object(addon, "PIECE", 1000):
            self.assertEqual(self.get(), DATA)
        self.assertTrue(762 <= len(self.shares) <= 1001, len(self.shares))   # of at least 3200 pieces: about each thousandth of the file
        self.assertEqual((self.shares, self.shares[-1]), (sorted(self.shares), 1))
        self.assertEqual(self.get(), DATA)
        self.assertTrue(25 <= len(self.shares) <= 49, len(self.shares))   # and of a small file as it comes, in pieces of 64 kB at most

    def test_a_server_that_sends_no_parts(self):
        self.site.parts = False
        self.site.plan = [("cut", 1_000_000)]
        self.assertEqual(self.get(), DATA)   # not the first part, and then all of it behind that
        self.assertEqual(self.site.asked, [(None, None), ("bytes=1000000-", None)])

    def test_a_file_that_changed_meanwhile(self):
        def changed(request):
            self.site.data, self.site.tag = OTHER, '"two"'
            request.answer("all", None)
        self.site.plan = [("cut", 1_000_000), changed]
        self.assertEqual(self.get(None), OTHER)   # the new one, whole: never the start of one file with the end of the other
        self.assertEqual(self.site.asked, [(None, None), ("bytes=1000000-", '"one"')])
        self.site.data, self.site.tag, self.site.plan = DATA, '"one"', [("cut", 1_000_000), changed]
        self.assertIn("does not match its checksum", self.fails())   # and where Valcon knows which file it wants, the new one is not it
        self.assertEqual(self.site.asked, [(None, None), ("bytes=1000000-", None)])

    def test_a_server_that_does_not_look_which_file_it_is(self):
        """Some hand out the rest of the file they have now, whatever file the rest was asked of. Without a checksum, only the mark on that
        answer shows that it is another file, and then all of the new one comes: never the start of one with the end of the other."""
        before, after = "Wed, 23 Dec 2026 10:00:00 GMT", "Thu, 24 Dec 2026 10:00:00 GMT"

        def changed(request):
            self.site.data, self.site.tag, self.site.date = OTHER, new_tag, new_date
            request.answer("all", None)

        def unmarked(request):   # the rest of the new file, and nothing on it that says which file it is
            first = int(request.headers["Range"][6:-1])
            request.send_response(206)
            request.send_header("Content-Range", f"bytes {first}-{len(DATA) - 1}/{len(DATA)}")
            request.send_header("Content-Length", str(len(DATA) - first))
            request.end_headers()
            request.wfile.write(OTHER[first:])
        self.site.careless = True
        for tag, date, new_tag, new_date in (('"one"', None, '"two"', None), (None, before, None, after), ('W/"about"', before, 'W/"about"', after)):
            with self.subTest(tag=tag, date=date):
                self.site.data, self.site.tag, self.site.date, self.site.plan = DATA, tag, date, [("cut", 1_000_000), changed]
                self.assertEqual(self.get(None), OTHER)
                self.assertEqual(self.site.asked, [(None, None), ("bytes=1000000-", date or tag), (None, None)])
                self.assertIn("a part of another file", "".join(self.said))
        self.site.data, self.site.tag, self.site.date, self.site.plan = DATA, '"one"', None, [("cut", 1_000_000), unmarked]
        self.assertEqual(self.get(None), DATA)   # what does not say that it is the same file is not taken for it
        self.assertEqual(self.site.asked, [(None, None), ("bytes=1000000-", '"one"'), (None, None)])
        self.site.plan = [("cut", 1_000_000)]   # and the rest of the same file is taken from this server as from any other
        self.assertEqual(self.get(None), DATA)
        self.assertEqual(self.site.asked, [(None, None), ("bytes=1000000-", '"one"')])
        self.site.plan = [("cut", 1_000_000), changed]   # with a checksum nothing has to show it: the wrong file is noticed at the end
        self.assertIn("does not match its checksum", self.fails())
        self.assertEqual(self.site.asked, [(None, None), ("bytes=1000000-", None)])

    def test_what_shows_that_it_is_the_same_file(self):
        """A file without a checksum must not be put together from two files. With one, that would be noticed anyway."""
        self.site.plan = [("cut", 1_000_000)]
        self.assertEqual(self.get(None), DATA)
        self.assertEqual(self.site.asked, [(None, None), ("bytes=1000000-", '"one"')])   # the server's own mark for this very file
        for tag in (None, 'W/"about"'):   # a date does it too, and a mark for files that are only alike does not
            self.site.tag, self.site.date, self.site.plan = tag, "Wed, 23 Dec 2026 10:00:00 GMT", [("cut", 1_000_000)]
            self.assertEqual(self.get(None), DATA)
            self.assertEqual(self.site.asked, [(None, None), ("bytes=1000000-", "Wed, 23 Dec 2026 10:00:00 GMT")])
        self.site.tag, self.site.date, self.site.plan = None, None, [("cut", 1_000_000)]
        self.assertEqual(self.get(None), DATA)
        self.assertEqual(self.site.asked, [(None, None), (None, None)])   # nothing shows it, so all of it comes once more
        self.site.plan = [("cut", 1_000_000)]
        self.assertEqual(self.get(), DATA)
        self.assertEqual(self.site.asked, [(None, None), ("bytes=1000000-", None)])   # the checksum will show it

    def test_another_part_than_the_one_asked_for(self):
        def other_part(request):
            request.send_response(206)
            request.send_header("Content-Range", f"bytes 0-{len(DATA) - 1}/{len(DATA)}")
            request.send_header("Content-Length", str(len(DATA)))
            request.end_headers()
            request.wfile.write(DATA)

        def other_size(request):
            request.send_response(206)
            request.send_header("Content-Range", f"bytes 1000000-{len(DATA)}/{len(DATA) + 1}")
            request.send_header("Content-Length", str(len(DATA) + 1 - 1_000_000))
            request.end_headers()
            request.wfile.write(DATA[1_000_000:] + b"!")
        for wrong in (other_part, other_size, ("status", 416), ("status", 400)):   # the last ones: a server that hands out no rest of this file
            self.site.plan = [("cut", 1_000_000), wrong, ("cut", 2_000_000)]
            self.assertEqual(self.get(), DATA)
            self.assertEqual([asked[0] for asked in self.site.asked], [None, "bytes=1000000-", None, None])   # then all of it, and no part again
        self.site.plan = [("cut", 1_000_000), ("status", 400), ("status", 400)]   # and one that hands out nothing at all any more
        self.assertEqual(self.fails(), NOT_THERE)
        self.assertEqual(len(self.site.asked), 3)

    def test_a_server_that_is_busy(self):
        self.site.plan = [("status", 503), ("status", 429), ("cut", 1_000_000), ("status", 502)]
        self.assertEqual(self.get(), DATA)
        self.assertEqual(self.clock.waits, [1, 2, 1])   # longer each time, and from the start again after a try that brought something
        self.assertEqual([asked[0] for asked in self.site.asked], [None, None, None, "bytes=1000000-", "bytes=1000000-"])

    def test_it_gives_up_in_plain_words(self):
        self.site.plan = [("cut", 1_000_000)] + [("cut", 0)] * 20
        self.assertEqual(self.fails(), CUT)
        self.assertEqual(self.clock.waits, [1, 2, 4, 8, 15, 30, 30])   # a minute and a half without anything new
        self.assertEqual(self.clock.now - 1000, addon.PATIENCE)
        self.assertEqual(self.read()[-1], "Waiting for the connection")
        self.assertIn("closed early", self.said[-1])   # what the network said is in the log only
        self.site.plan = [("cut", 1)] * 20   # each try brings a little: that has an end too
        with mock.patch.object(addon, "TRIES", 5):
            self.assertEqual(self.fails(), CUT)
        self.assertEqual((len(self.site.asked), self.clock.waits), (5, []))
        self.site.plan = [("cut", 1 << 20)] * 3   # but each megabyte that came is worth one more try, however many a large file takes on a bad line
        with mock.patch.object(addon, "TRIES", 2):
            self.assertEqual(self.get(), DATA)
            self.site.plan = [("cut", 1 << 20)] + [("cut", 1 << 19)] * 5
            self.assertEqual(self.fails(), CUT)
        self.assertEqual(len(self.site.asked), 4)   # one megabyte and three halves: that was all the tries they are worth

    def test_a_line_that_says_nothing(self):
        """Nothing comes, and nothing says that it is over. Each try listens for a while, and all of them together for no longer than the
        patience: the wait before a try and the time a try listens both count."""
        real, listened = urllib.request.urlopen, []

        def silent(request, timeout):
            listened.append(timeout)
            self.clock.now += timeout
            raise TimeoutError("timed out")
        with mock.patch.object(urllib.request, "urlopen", silent):
            self.assertEqual(self.fails(), CUT)
        self.assertEqual((listened, self.clock.waits, self.clock.now - 1000), ([30, 30, 27], [1, 2], addon.PATIENCE))

        def silent_later(request, timeout):   # the same after a part of the file has come
            if not listened:
                listened.append(timeout)
                return real(request, timeout=timeout)
            return silent(request, timeout)
        listened.clear()
        self.clock.now, self.site.plan = 2000.0, [("cut", 1_000_000)]
        with mock.patch.object(urllib.request, "urlopen", silent_later):
            self.assertEqual(self.fails(), CUT)
        self.assertEqual((listened, self.clock.waits, self.clock.now - 2000), ([30, 30, 30, 27], [1, 2], addon.PATIENCE))
        # The last try always gets a little time, so a line that has just come back is not missed by a second.
        with mock.patch.object(addon, "PATIENCE", 33), mock.patch.object(urllib.request, "urlopen", silent):
            listened.clear()
            self.assertEqual(self.fails(), CUT)
        self.assertEqual(listened, [30, 10])

    def test_without_a_connection_it_says_so_at_once(self):
        away = (urllib.error.URLError(socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution")),
                urllib.error.URLError(OSError(errno.ENETUNREACH, "Network is unreachable")))
        for error in away:
            with mock.patch.object(urllib.request, "urlopen", side_effect=error):
                self.assertEqual(self.fails(), NO_NETWORK)
            self.assertEqual(self.clock.waits, [])

    def test_a_network_that_answers_in_the_server_s_place(self):
        """As one does that wants a sign-in first. Waiting changes nothing about it, and "check your connection" would not help."""
        error = urllib.error.URLError(ssl.SSLCertVerificationError(1, "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: self-signed certificate"))
        with mock.patch.object(urllib.request, "urlopen", side_effect=error) as tries:
            self.assertEqual(self.fails(), "The download's server could not be recognized. Does this network want a sign-in first, or is the computer's clock wrong?")
        self.assertEqual((tries.call_count, self.clock.waits), (1, []))

    def test_a_connection_that_comes_back(self):
        real, tries = urllib.request.urlopen, []

        def at_times(request, **options):
            tries.append(request)
            if len(tries) in (2, 3):
                raise urllib.error.URLError(socket.gaierror(socket.EAI_AGAIN, "Temporary failure in name resolution"))
            return real(request, **options)
        self.site.plan = [("cut", 1_000_000)]
        with mock.patch.object(urllib.request, "urlopen", at_times):
            self.assertEqual(self.get(), DATA)
        self.assertEqual((self.clock.waits, self.site.asked), ([1, 2], [(None, None), ("bytes=1000000-", None)]))
        self.assertEqual(self.read().count("Waiting for the connection"), 1)
        self.assertEqual(self.read()[-1], "Downloading")
        # Who shows the download in its own way can say that it waits: twice here, with as much as is here, and not once it goes on.
        self.assertEqual([share for share, waits in zip(self.shares, self.waited) if waits], [round(1_000_000 / len(DATA), 3)] * 2)
        self.assertEqual((self.waited[0], self.waited[-1], self.shares, self.shares[-1]), (False, False, sorted(self.shares), 1))

    def test_a_server_that_says_no(self):
        for status in (403, 404, 410):
            self.site.plan = [("status", status)]
            self.assertEqual(self.fails(), NOT_THERE)
            self.assertEqual((len(self.site.asked), self.clock.waits), (1, []))   # asking again would change nothing

    def test_a_file_of_unknown_length(self):
        def endless(request):
            request.send_response(200)
            request.end_headers()
            request.wfile.write(b"some of it")
            request.close_connection = True
        self.site.plan = [endless]
        self.assertEqual(self.fails(), NOT_THERE)
        self.assertEqual(len(self.site.asked), 1)

    def test_a_disk_that_takes_no_more(self):
        """That is not the connection's fault, and waiting for it would change nothing."""
        folder, self.file = self.file.parent, pathlib.Path("/dev/full")
        self.assertEqual(self.fails(), NO_ROOM)
        self.assertEqual((len(self.site.asked), self.clock.waits), (1, []))
        self.assertIn("No space left", self.said[-1])   # the log says which trouble it was
        self.file = folder / "no such folder/file"
        self.assertEqual(self.fails(), NO_ROOM)
        self.assertEqual(self.site.asked, [])

    def test_a_wrong_checksum(self):
        self.assertRegex(self.fails("0" * 64), r"^The download does not match its checksum: http://127\.0\.0\.1:\d+/file$")
        self.assertEqual(len(self.site.asked), 1)   # the same file would come again


if __name__ == "__main__":
    unittest.main()
