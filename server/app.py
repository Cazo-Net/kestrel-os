#!/usr/bin/env python3
"""Serve Valcon's website, and send downloads and updates to a storage bucket.

    /                 files in site/
    /download/...     redirected to the bucket, for the system image
    /apt/...          redirected to the bucket, for the update repository

The bucket is private. A redirect carries a link that is valid for one file and one
hour. Large files therefore never pass through this program.

Without the bucket's settings, or while RELEASED is not "yes", /download and /apt
answer 404. It needs nothing beyond Python's standard library.

Settings: PORT, RELEASED, NOINDEX, and BUCKET, ENDPOINT, REGION, ACCESS_KEY_ID,
SECRET_ACCESS_KEY and PATH_STYLE for the bucket.
"""
import datetime
import hashlib
import hmac
import http.server
import mimetypes
import os
import pathlib
import posixpath
import urllib.parse

SITE = pathlib.Path(__file__).resolve().parent / "site"
LINK_SECONDS = 3600
SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
                               "img-src 'self' data:; font-src 'self'; connect-src 'self'; "
                               "base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "Referrer-Policy": "no-referrer",
    "Strict-Transport-Security": "max-age=31536000",
    "X-Content-Type-Options": "nosniff",
}
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("image/webp", ".webp")


class Bucket:
    """Makes signed links to an S3-compatible bucket (AWS Signature Version 4)."""

    def __init__(self, env):
        self.name = env["BUCKET"]
        self.region = env.get("REGION", "auto")
        self.key, self.secret = env["ACCESS_KEY_ID"], env["SECRET_ACCESS_KEY"]
        url = urllib.parse.urlsplit(env["ENDPOINT"])
        self.scheme, self.host, self.prefix = url.scheme, url.netloc, ""
        if env.get("PATH_STYLE") == "yes":
            self.prefix = "/" + self.name
        else:
            self.host = f"{self.name}.{url.netloc}"

    def link(self, method, key, now=None):
        now = now or datetime.datetime.now(datetime.timezone.utc)
        stamp = now.strftime("%Y%m%dT%H%M%SZ")
        scope = f"{stamp[:8]}/{self.region}/s3/aws4_request"
        path = urllib.parse.quote(f"{self.prefix}/{key}", safe="/~")
        query = urllib.parse.urlencode(sorted({
            "X-Amz-Algorithm": "AWS4-HMAC-SHA256",
            "X-Amz-Credential": f"{self.key}/{scope}",
            "X-Amz-Date": stamp,
            "X-Amz-Expires": str(LINK_SECONDS),
            "X-Amz-SignedHeaders": "host",
        }.items()), quote_via=urllib.parse.quote, safe="~")
        request = f"{method}\n{path}\n{query}\nhost:{self.host}\n\nhost\nUNSIGNED-PAYLOAD"
        digest = hashlib.sha256(request.encode()).hexdigest()
        secret = f"AWS4{self.secret}".encode()
        for part in scope.split("/"):
            secret = hmac.digest(secret, part.encode(), "sha256")
        text = f"AWS4-HMAC-SHA256\n{stamp}\n{scope}\n{digest}"
        signature = hmac.new(secret, text.encode(), "sha256").hexdigest()
        return f"{self.scheme}://{self.host}{path}?{query}&X-Amz-Signature={signature}"


def clean_path(target):
    """The decoded path of a request, or None if it tries to leave the site."""
    path = urllib.parse.unquote(target.partition("?")[0].partition("#")[0])
    if not path.startswith("/") or "\\" in path or any(ord(c) < 32 for c in path):
        return None
    if any(part.startswith(".") for part in path.split("/")):
        return None
    return posixpath.normpath("/" + path.lstrip("/")) + ("/" if path.endswith("/") and path != "/" else "")


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version, sys_version = "Valcon", ""
    timeout = 30
    bucket = None
    released = noindex = False

    def do_GET(self):
        path = clean_path(self.path)
        if path is None:
            return self.missing()
        if path == "/health":
            return self.reply(200, b"ok\n", "text/plain")
        if path.startswith(("/apt/", "/download/")) and not path.endswith("/"):
            if self.released and self.bucket:
                return self.reply(302, b"", "text/plain", {
                    "Location": self.bucket.link(self.command, path[1:]), "Cache-Control": "no-store"})
            return self.missing()
        file = SITE / path[1:]
        if file.is_dir():
            if not path.endswith("/"):
                return self.reply(301, b"", "text/plain", {"Location": path + "/"})
            file /= "index.html"
        if not file.is_file():
            return self.missing()
        self.send_file(file)

    do_HEAD = do_GET

    def missing(self):
        page = SITE / "404.html"
        self.reply(404, page.read_bytes() if page.is_file() else b"Not found\n", "text/html; charset=utf-8")

    def send_file(self, file, _cache={}):
        if file not in _cache:
            body = file.read_bytes()
            _cache[file] = body, '"%s"' % hashlib.sha256(body).hexdigest()[:20]
        body, etag = _cache[file]
        kind = mimetypes.guess_type(file.name)[0] or "application/octet-stream"
        if kind.startswith("text/") or kind.endswith(("javascript", "json", "svg+xml")):
            kind += "; charset=utf-8"
        # Pages must be checked each time; fonts and pictures may be a day old.
        fixed = file.suffix in (".woff2", ".webp", ".png", ".svg")
        headers = {"ETag": etag, "Cache-Control": "public, max-age=86400" if fixed else "no-cache"}
        if self.headers.get("If-None-Match") == etag:
            return self.reply(304, b"", kind, headers)
        self.reply(200, body, kind, headers)

    def reply(self, status, body, kind, headers={}):
        self.send_response(status)
        for name, value in {**SECURITY_HEADERS, **headers}.items():
            self.send_header(name, value)
        if self.noindex:
            self.send_header("X-Robots-Tag", "noindex, nofollow")
        if status != 304:
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def log_message(self, format, *args):
        pass    # visitors are not logged


def main(env=os.environ):
    Handler.released = env.get("RELEASED") == "yes"
    Handler.noindex = env.get("NOINDEX") == "yes"
    Handler.bucket = Bucket(env) if env.get("BUCKET") else None
    http.server.ThreadingHTTPServer(("", int(env.get("PORT", 8080))), Handler).serve_forever()


if __name__ == "__main__":
    main()
