"""A loopback forward proxy that all Chromium traffic goes through.

Chromium resolves DNS itself, so checking a URL before navigation is not enough: the name could
resolve to an internal address a moment later. Behind a proxy, the proxy resolves. It applies the
same netguard rules and connects to the exact address it validated.
"""

import asyncio
import logging
from urllib.parse import urlsplit

from app.security.netguard import BlockedTarget, resolve_checked

log = logging.getLogger(__name__)


async def _pipe(reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
    try:
        while data := await reader.read(65536):
            writer.write(data)
            await writer.drain()
    except (ConnectionError, OSError):
        pass
    finally:
        writer.close()


class EgressProxy:
    def __init__(self):
        self._server: asyncio.Server | None = None
        self.blocked: list[str] = []

    async def start(self) -> str:
        if self._server is None:
            self._server = await asyncio.start_server(self._handle, "127.0.0.1", 0)
        return f"http://127.0.0.1:{self._server.sockets[0].getsockname()[1]}"

    async def stop(self) -> None:
        if self._server:
            self._server.close()
            self._server = None

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        upstream = None
        try:
            head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), 30)
            lines = head.decode("latin-1").split("\r\n")
            method, target, version = lines[0].split(" ", 2)
            if method == "CONNECT":
                host, _, port = target.rpartition(":")
                host = host.strip("[]").lower()
                port = int(port)
            else:
                parts = urlsplit(target)
                if parts.scheme != "http" or not parts.hostname:
                    raise BlockedTarget("Unsupported proxy request")
                host, port = parts.hostname.lower(), parts.port or 80
            ip = await resolve_checked(host, port)
            upstream_reader, upstream = await asyncio.wait_for(asyncio.open_connection(ip, port), 20)
            if method == "CONNECT":
                writer.write(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            else:
                path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
                headers = [h for h in lines[1:] if h and not h.lower().startswith(("proxy-", "connection:"))]
                # One request per connection, so a connection is never reused for another host.
                headers.append("Connection: close")
                upstream.write(("\r\n".join([f"{method} {path} {version}", *headers]) + "\r\n\r\n").encode("latin-1"))
            await asyncio.gather(_pipe(reader, upstream), _pipe(upstream_reader, writer))
        except BlockedTarget as exc:
            log.warning("Egress blocked: %s", exc)
            self.blocked = [*self.blocked[-99:], str(exc)]
            writer.write(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        except (asyncio.TimeoutError, asyncio.IncompleteReadError, asyncio.LimitOverrunError, OSError, ValueError):
            writer.write(b"HTTP/1.1 502 Bad Gateway\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")
        finally:
            writer.close()
            if upstream:
                upstream.close()


egress_proxy = EgressProxy()
