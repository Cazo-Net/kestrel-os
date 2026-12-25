"""The targets that a client has approved, and the check that every command must pass."""
import datetime
import functools
import ipaddress
import re
import socket
import tomllib
from urllib.parse import urlsplit

LABEL = r"[a-z0-9_](?:[a-z0-9_-]{0,61}[a-z0-9_])?"
HOSTNAME = re.compile(rf"(?=.{{1,253}}\Z){LABEL}(?:\.{LABEL})*\Z")
# No spaces, quotes or commas: some tools split a value at a comma.
URL_REST = re.compile(r"[A-Za-z0-9/._~%!$&()*+;=:@?-]*\Z")


class ScopeError(Exception):
    """A target that is malformed or not approved."""


@functools.lru_cache(1 << 16)     # each check of a target reads every entry of the scope again
def parse_host(text):
    """Return an address, a network or a lower-case host name."""
    text = text.strip().lower()
    try:
        net = ipaddress.ip_network(text, strict=False)
    except ValueError:
        pass
    else:
        if net.version == 6 and net.network_address.ipv4_mapped:
            raise ScopeError(f"{text}: write this as an IPv4 address")
        return net
    text = text.removesuffix(".")
    # "127.1", "0x7f000001" and "2130706433" are addresses in disguise.
    if not HOSTNAME.match(text) or re.fullmatch(r"\d+|0x[0-9a-f]*", text.rsplit(".", 1)[-1]):
        raise ScopeError(f"{text!r} is not a host name or an IP address")
    return text


class Target:
    """One thing to test: a host, a network, HOST:PORT or a web address."""

    def __init__(self, text):
        text = str(text).strip()
        self.port = None
        self.is_url = "://" in text
        if self.is_url:
            try:
                url = urlsplit(text)
                host, self.port = url.hostname, url.port
            except ValueError as e:
                raise ScopeError(f"{text!r} is not a valid web address") from e
            rest = text.split("://", 1)[1][len(url.netloc):]
            if url.scheme.lower() not in ("http", "https") or not host or "@" in url.netloc \
                    or not URL_REST.match(rest):
                raise ScopeError(f"{text!r} is not a plain http or https address")
            self.host = parse_host(host)
            if is_net(self.host) and self.host.num_addresses > 1:
                raise ScopeError(f"{text!r} is not a valid web address")
            self.text = f"{url.scheme.lower()}://{self._netloc()}{rest}"
        else:
            m = re.fullmatch(r"\[([0-9A-Fa-f:.]+)\](?::(\d{1,5}))?|([^:/]+):(\d{1,5})", text)
            if m and (m[2] or m[4]):
                self.port = int(m[2] or m[4])
                if not 0 < self.port < 65536:
                    raise ScopeError(f"{text!r} has an invalid port")
            self.host = parse_host((m[1] or m[3]) if m else text)
            self.text = self._netloc()

    def _netloc(self):
        host = self.host
        if is_net(host):
            host = str(host.network_address) if host.num_addresses == 1 else str(host)
            if ":" in host and (self.port or self.is_url):
                host = f"[{host}]"
        return f"{host}:{self.port}" if self.port else host


def is_net(host):
    return not isinstance(host, str)


def matches(host, entry):
    """Whether one scope entry covers all of host. "*.a.com" covers subdomains, not a.com."""
    if entry.startswith("*."):
        return isinstance(host, str) and host.endswith(entry[1:])
    entry = parse_host(entry)
    if is_net(host) != is_net(entry):
        return False
    if is_net(host):
        return host.version == entry.version and host.subnet_of(entry)
    return host == entry


def check_entry(text):
    """Return a scope entry in its standard form, or raise ScopeError."""
    text = text.strip().lower()
    if text.startswith("*."):
        name = parse_host(text[2:])
        if is_net(name) or "." not in name:
            raise ScopeError(f"{text!r} is too wide; name the client's own domain")
        return "*." + name
    host = parse_host(text)
    if is_net(host) and host.prefixlen == 0:
        raise ScopeError(f"{text!r} covers the whole internet")
    return Target(text).text if is_net(host) else host


class Scope:
    def __init__(self, client, authorisation, targets, exclude=(), start=None, end=None):
        self.client, self.authorisation = client, authorisation
        self.targets = [check_entry(t) for t in targets]
        self.exclude = [check_entry(t) for t in exclude]
        self.start, self.end = start, end

    @classmethod
    def load(cls, path):
        try:
            data = tomllib.loads(path.read_text())
            dates = [data.get(k) for k in ("start", "end")]
            if any(d is not None and type(d) is not datetime.date for d in dates):
                raise ScopeError("write start and end as dates, such as 2027-01-31")
            lists = [data["targets"], data.get("exclude", [])]
            if not all(isinstance(v, list) and all(isinstance(t, str) for t in v) for v in lists):
                raise ScopeError("targets and exclude must be lists of text")
            return cls(str(data["client"]), str(data["authorisation"]), *lists, *dates)
        except (ValueError, KeyError, ScopeError) as e:     # a ValueError is wrong TOML or no UTF-8
            raise ScopeError(f"{path}: {e if not isinstance(e, KeyError) else f'{e} is missing'}") from e

    def check_open(self, today=None):
        """Raise ScopeError if testing is not approved today."""
        today = today or datetime.date.today()
        if not self.targets:
            raise ScopeError("the scope has no targets yet")
        if not self.authorisation.strip():
            raise ScopeError("the scope does not name the client's written permission")
        if self.start and today < self.start:
            raise ScopeError(f"testing is not approved before {self.start}")
        if self.end and today > self.end:
            raise ScopeError(f"the approval ended on {self.end}")

    def check(self, target, passive=False):
        """Return a Target, or raise ScopeError if it is not approved.

        passive is for tools that only look a domain up in public sources. They may be
        given a.com when the scope lists only *.a.com.
        """
        t = target if isinstance(target, Target) else Target(target)
        for entry in self.exclude:
            if self._excluded(t.host, entry):
                raise ScopeError(f"{t.text} is excluded by {entry}")
        wide = passive and isinstance(t.host, str) and f"*.{t.host}" in self.targets
        if not wide and not any(matches(t.host, entry) for entry in self.targets):
            raise ScopeError(f"{t.text} is not in the approved scope")
        return t

    def check_addresses(self, targets):
        """Refuse a host name that points into an excluded address or network, as far as DNS says now.

        Returns {name: its addresses} of the names that were looked up, so that the scan can be held to them.
        """
        checked, lost = {}, {}
        nets = [n for n in (parse_host(e) for e in self.exclude if not e.startswith("*.")) if is_net(n)]
        for text in targets if nets else []:
            host = Target(text).host
            if is_net(host):
                continue
            try:
                found = socket.getaddrinfo(host, None)
            except (OSError, UnicodeError):
                lost[host] = True   # a scanner asks DNS itself, later, and nobody would check what it is told then
                continue
            for *_, where in found:
                address = ipaddress.ip_address(where[0].split("%")[0])
                address = getattr(address, "ipv4_mapped", None) or address
                if any(address.version == n.version and address in n for n in nets):
                    raise ScopeError(f"{host} points to {address}, which is excluded")
                checked.setdefault(host, {})[str(address)] = True
        if lost:
            raise ScopeError(f"{', '.join(list(lost)[:10])}{' and others' if len(lost) > 10 else ''}: DNS gives no address now, so "
                             "it can't be checked against the excluded addresses. Leave it out")
        return {host: list(found) for host, found in checked.items()}

    @staticmethod
    def _excluded(host, entry):
        """An excluded name also excludes its subdomains; a network is out if any part is."""
        if entry.startswith("*."):
            return matches(host, entry)
        other = parse_host(entry)
        if is_net(host) and is_net(other):
            return host.version == other.version and host.overlaps(other)
        return host == other or (isinstance(host, str) and isinstance(other, str) and host.endswith("." + other))
