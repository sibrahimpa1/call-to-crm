"""Outgoing requests to URLs a person typed in. The address is checked twice: when the URL is saved and
again at delivery, where the host is resolved once, every answer must be a public address, and the
connection goes to exactly the address that was checked (so DNS can't change in between). Redirects are
never followed."""
import http.client
import ipaddress
import socket
import ssl
from urllib.parse import urlsplit


class Refused(ValueError):
    """This URL must not be called."""


def _public(ip):
    a = ipaddress.ip_address(ip)
    a = getattr(a, "ipv4_mapped", None) or a
    return a.is_global and not a.is_multicast


def check_url(url):
    """Syntax and literal addresses only; returns (host, port, path). Raises Refused."""
    if not isinstance(url, str) or len(url) > 500 or any(c.isspace() or ord(c) < 32 for c in url):
        raise Refused("not a valid URL")
    try:
        u = urlsplit(url)
        port = u.port or 443
    except ValueError:
        raise Refused("not a valid URL")
    if u.scheme != "https" or not u.hostname:
        raise Refused("webhook URLs must use https")
    if u.username or u.password:
        raise Refused("webhook URLs can't carry a user name or password")
    if port != 443:
        raise Refused("webhook URLs must use port 443")
    host = u.hostname.lower().rstrip(".")
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal is not None and not _public(host):
        raise Refused("webhook URLs must point to a public address")
    last = host.rsplit(".", 1)[-1]
    if literal is None and ("." not in host or last in ("localhost", "local", "internal", "lan") or last.isdigit() or last.startswith("0x")):
        raise Refused("webhook URLs must point to a public host name")
    return host, port, (u.path or "/") + ("?" + u.query if u.query else "")


def resolve(host, port=443):
    return sorted({r[4][0] for r in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)})


def pinned_address(host, port=443, resolver=resolve):
    ips = resolver(host, port)
    if not ips:
        raise Refused(f"{host} does not resolve")
    if not all(_public(ip) for ip in ips):
        raise Refused(f"{host} resolves to a private address")
    return ips[0]


class _Pinned(http.client.HTTPSConnection):
    def __init__(self, host, ip, port, timeout):
        super().__init__(host, port, timeout=timeout, context=ssl.create_default_context())
        self._ip = ip

    def connect(self):
        raw = socket.create_connection((self._ip, self.port), self.timeout)
        self.sock = self._context.wrap_socket(raw, server_hostname=self.host)


def post(url, body, headers, timeout=8, resolver=resolve, connection=_Pinned):
    host, port, path = check_url(url)
    conn = connection(host, pinned_address(host, port, resolver), port, timeout)
    try:
        conn.request("POST", path, body=body, headers=dict(headers, **{"Content-Type": "application/json"}))
        status = conn.getresponse().status
    finally:
        conn.close()
    if not 200 <= status < 300:                      # a redirect counts as a failure too
        raise ConnectionError(f"{host} answered {status}")
    return {"status": status}
