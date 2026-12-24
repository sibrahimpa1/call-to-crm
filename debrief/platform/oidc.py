"""Checks the bearer token Google Pub/Sub puts on a push request: an RS256 JWT signed by one of Google's
published keys, for our audience, from our service account, and not expired. Standard library only; the
signature check is the PKCS#1 v1.5 comparison against the full expected block.

The demo has no Google, so DemoIssuer makes its own key pair in memory and signs tokens the same way."""
import base64
import functools
import hashlib
import hmac
import json
import random
import time
import urllib.request

ISSUERS = ("https://accounts.google.com", "accounts.google.com")
CERTS = "https://www.googleapis.com/oauth2/v3/certs"
SHA256_PREFIX = bytes.fromhex("3031300d060960864801650304020105000420")
LEEWAY = 60


def b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def b64e(b):
    return base64.urlsafe_b64encode(b).rstrip(b"=").decode()


def _block(message, size):
    tail = SHA256_PREFIX + hashlib.sha256(message).digest()
    return b"\x00\x01" + b"\xff" * (size - len(tail) - 3) + b"\x00" + tail


def verify(token, keys, audience, email, now):
    """keys: {kid: (n, e)}. Returns the claims, or raises PermissionError with the reason."""
    try:
        head, claims, sig = token.split(".")
        h, c, s = json.loads(b64d(head)), json.loads(b64d(claims)), b64d(sig)
        alg, kid = h["alg"], h["kid"]
        exp = float(c["exp"])
    except (ValueError, KeyError, TypeError, AttributeError):
        raise PermissionError("not a signed token")
    if alg != "RS256" or kid not in keys:
        raise PermissionError("unknown signing key")
    n, e = keys[kid]
    size = (n.bit_length() + 7) // 8
    if len(s) != size or not hmac.compare_digest(pow(int.from_bytes(s, "big"), e, n).to_bytes(size, "big"), _block(f"{head}.{claims}".encode(), size)):
        raise PermissionError("bad token signature")
    if c.get("iss") not in ISSUERS or not audience or c.get("aud") != audience:
        raise PermissionError("token is for someone else")
    if not email or c.get("email") != email or c.get("email_verified") is not True:
        raise PermissionError("token is from another account")
    if exp + LEEWAY < now:
        raise PermissionError("token expired")
    return c


class GoogleKeys:
    """Google's current signing keys, fetched over https and kept for an hour."""

    def __init__(self, clock=time.time):
        self.clock, self.keys, self.at = clock, {}, 0

    def __call__(self):  # pragma: no cover - needs the network
        if not self.keys or self.clock() - self.at > 3600:
            with urllib.request.urlopen(CERTS, timeout=5) as r:
                ks = json.loads(r.read(200_000))["keys"]
            self.keys = {k["kid"]: (int.from_bytes(b64d(k["n"]), "big"), int.from_bytes(b64d(k["e"]), "big")) for k in ks if k.get("kty") == "RSA"}
            self.at = self.clock()
        return self.keys


def _prime(rnd, bits):
    while True:
        p = rnd.getrandbits(bits) | (3 << (bits - 2)) | 1
        if any(p % q == 0 for q in (3, 5, 7, 11, 13, 17, 19, 23, 29, 31)) or p % 65537 == 1:
            continue
        d, r = p - 1, 0
        while d % 2 == 0:
            d, r = d // 2, r + 1
        for _ in range(16):
            x = pow(rnd.randrange(2, p - 1), d, p)
            if x in (1, p - 1):
                continue
            for _ in range(r - 1):
                x = pow(x, 2, p)
                if x == p - 1:
                    break
            else:
                break
        else:
            return p


class DemoIssuer:
    """Stands in for Google in the demo and the tests. The key exists only in this process."""
    kid = "demo"

    def __init__(self, seed=None, bits=1024):
        rnd = random.Random(seed) if seed is not None else random.SystemRandom()
        p, q = _prime(rnd, bits // 2), _prime(rnd, bits // 2)
        self.n, self.e = p * q, 65537
        self.d = pow(self.e, -1, (p - 1) * (q - 1))

    def __call__(self):
        return {self.kid: (self.n, self.e)}

    def token(self, audience, email, now, **over):
        claims = {"iss": ISSUERS[0], "aud": audience, "email": email, "email_verified": True, "iat": int(now), "exp": int(now) + 3600, **over}
        msg = b64e(json.dumps({"alg": "RS256", "kid": self.kid, "typ": "JWT"}).encode()) + "." + b64e(json.dumps(claims).encode())
        size = (self.n.bit_length() + 7) // 8
        sig = pow(int.from_bytes(_block(msg.encode(), size), "big"), self.d, self.n).to_bytes(size, "big")
        return msg + "." + b64e(sig)


@functools.lru_cache(maxsize=1)
def demo_issuer():
    return DemoIssuer()
