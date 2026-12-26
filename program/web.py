"""Small fetches that can't wait for yt-dlp: its own updates, and the first glimpse of a link."""

from __future__ import annotations

import gzip
import os
import ssl
import urllib.request


def trust_more_certificates() -> None:
    """Trust what Windows trusts and also the usual list of certificates, here and in yt-dlp.

    Virus scanners that look into secure connections only add themselves to Windows' own list.
    """
    try:
        import certifi

        os.environ["SSL_CERT_FILE"] = certifi.where()
    except ImportError:
        pass


def get(address: str, timeout: float) -> bytes:
    trusted = ssl.create_default_context()
    trusted.verify_flags &= ~ssl.VERIFY_X509_STRICT  # some virus scanners have slightly irregular certificates
    wanted = urllib.request.Request(address, headers={"Accept-Encoding": "gzip"})
    with urllib.request.urlopen(wanted, timeout=timeout, context=trusted) as reply:
        content = reply.read()
        return gzip.decompress(content) if reply.headers["Content-Encoding"] == "gzip" else content
