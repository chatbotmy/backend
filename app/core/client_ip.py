"""Alamat IP klien yang sebenarnya di belakang reverse proxy tepercaya.

X-Forwarded-For hanya dibaca jika koneksi datang dari TRUSTED_PROXIES. Daftar
dibaca dari kanan, dan alamat pertama yang bukan proxy tepercaya dianggap klien.
Alamat di sebelah kirinya dapat dipalsukan klien, sehingga diabaikan.
"""

import ipaddress
from collections.abc import Iterable, Sequence

from pydantic import IPvAnyNetwork

Address = ipaddress.IPv4Address | ipaddress.IPv6Address
MAX_LENGTH = 45


def _parse(value: str) -> Address | None:
    try:
        return ipaddress.ip_address(value.strip())
    except ValueError:
        return None


def _is_trusted(address: Address | None, proxies: Sequence[IPvAnyNetwork]) -> bool:
    return address is not None and any(address in network for network in proxies)


def resolve(peer: str | None, forwarded: Iterable[str], proxies: Sequence[IPvAnyNetwork]) -> str:
    if not peer:
        return "unknown"
    current = peer
    if not _is_trusted(_parse(peer), proxies):
        return current[:MAX_LENGTH]
    entries = [part for header in forwarded for part in header.split(",")]
    for entry in reversed(entries):
        address = _parse(entry)
        if address is None:
            break
        current = str(address)
        if not _is_trusted(address, proxies):
            break
    return current[:MAX_LENGTH]
