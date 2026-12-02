# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Taofeek
"""A small Home Assistant client: REST, WebSocket and login, standard library only."""

from __future__ import annotations

import base64
import hashlib
import json
import os
import socket
import ssl
import struct
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable
from typing import Any, Self

DEFAULT_TIMEOUT = 30
_WS_GUID = "258EAFA5-E914-47DA-95CA-C5AB0DC85B11"
_OP_CONTINUATION, _OP_TEXT, _OP_CLOSE, _OP_PING, _OP_PONG = 0x0, 0x1, 0x8, 0x9, 0xA

# The decoy is always reached directly. Never send its token through a proxy.
_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


class HAError(Exception):
    """Home Assistant returned an error, or couldn't be reached."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


class HomeAssistant:
    """REST client for one Home Assistant instance."""

    def __init__(self, url: str, token: str | None = None, timeout: float = DEFAULT_TIMEOUT):
        self.url = url.rstrip("/")
        self.token = token
        self.timeout = timeout

    def request(
        self,
        method: str,
        path: str,
        data: Any = None,
        *,
        form: bool = False,
        auth: bool = True,
        headers: dict[str, str] | None = None,
    ) -> Any:
        headers = dict(headers or {})
        body = None
        if data is not None:
            if form:
                body = urllib.parse.urlencode(data).encode()
                headers["Content-Type"] = "application/x-www-form-urlencoded"
            else:
                body = json.dumps(data).encode()
                headers["Content-Type"] = "application/json"
        if auth and self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        req = urllib.request.Request(self.url + path, data=body, headers=headers, method=method)
        try:
            with _OPENER.open(req, timeout=self.timeout) as resp:
                payload = resp.read()
        except urllib.error.HTTPError as err:
            detail = err.read().decode(errors="replace").strip()[:300]
            raise HAError(f"{method} {path}: HTTP {err.code} {detail}".strip(), err.code) from None
        except (urllib.error.URLError, OSError) as err:
            reason = getattr(err, "reason", err)
            raise HAError(f"Can't reach Home Assistant at {self.url} ({reason})") from None
        if not payload:
            return None
        text = payload.decode()
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            return text

    # Convenience wrappers for the REST API.

    def get(self, path: str) -> Any:
        return self.request("GET", path)

    def post(self, path: str, data: Any = None) -> Any:
        return self.request("POST", path, {} if data is None else data)

    def delete(self, path: str) -> Any:
        return self.request("DELETE", path)

    def states(self) -> list[dict[str, Any]]:
        return self.get("/api/states")

    def call(self, domain: str, service: str, data: dict[str, Any] | None = None) -> Any:
        return self.post(f"/api/services/{domain}/{service}", data or {})

    def call_with_response(
        self, domain: str, service: str, data: dict[str, Any] | None = None
    ) -> Any:
        reply = self.post(f"/api/services/{domain}/{service}?return_response", data or {})
        return reply.get("service_response") if isinstance(reply, dict) else reply

    def render(self, template: str) -> str:
        return self.post("/api/template", {"template": template})

    def fire(self, event_type: str, data: dict[str, Any] | None = None) -> Any:
        return self.post(f"/api/events/{event_type}", data or {})

    def history(self, start: str, end: str, entity_ids: list[str]) -> list[list[dict[str, Any]]]:
        query = urllib.parse.urlencode(
            {
                "filter_entity_id": ",".join(entity_ids),
                "end_time": end,
                "significant_changes_only": "0",
            }
        )
        path = f"/api/history/period/{urllib.parse.quote(start)}?{query}&minimal_response&no_attributes"
        return self.get(path) or []

    def websocket(self) -> WebSocket:
        if not self.token:
            raise HAError("No access token to open a WebSocket with")
        return WebSocket(self.url, self.token, self.timeout)


# Logging in. Home Assistant uses OAuth-style codes; these helpers do the
# same steps its own web page does during onboarding and login.


def client_ids(url: str) -> tuple[str, str]:
    """Return the client id and redirect URI Decoyhouse logs in with."""
    base = url.rstrip("/")
    return f"{base}/", f"{base}/?auth_callback=1"


def exchange_code(ha: HomeAssistant, code: str) -> dict[str, Any]:
    client_id, _ = client_ids(ha.url)
    return ha.request(
        "POST",
        "/auth/token",
        {"grant_type": "authorization_code", "code": code, "client_id": client_id},
        form=True,
        auth=False,
    )


def login(ha: HomeAssistant, username: str, password: str) -> dict[str, Any]:
    """Log in with a user name and password and return fresh tokens."""
    client_id, redirect_uri = client_ids(ha.url)
    flow = ha.request(
        "POST",
        "/auth/login_flow",
        {"client_id": client_id, "handler": ["homeassistant", None], "redirect_uri": redirect_uri},
        auth=False,
    )
    result = ha.request(
        "POST",
        f"/auth/login_flow/{flow['flow_id']}",
        {"client_id": client_id, "username": username, "password": password},
        auth=False,
    )
    if result.get("type") != "create_entry":
        raise HAError("Home Assistant rejected the decoy's saved login", 401)
    return exchange_code(ha, result["result"])


# WebSocket. Home Assistant's WebSocket API does things REST can't, such as
# making long-lived tokens and changing what voice assistants can see.


class WebSocket:
    """Minimal WebSocket client for Home Assistant's /api/websocket."""

    def __init__(self, url: str, token: str, timeout: float = DEFAULT_TIMEOUT) -> None:
        parts = urllib.parse.urlsplit(url)
        secure = parts.scheme == "https"
        host = parts.hostname or "localhost"
        port = parts.port or (443 if secure else 80)
        sock = socket.create_connection((host, port), timeout=timeout)
        if secure:
            sock = tls_context().wrap_socket(sock, server_hostname=host)
        self._sock = sock
        self._file = sock.makefile("rb")
        self._next_id = 1
        try:
            self._handshake(parts.netloc)
            self._authenticate(token)
        except BaseException:
            self.close()
            raise

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.close()

    def command(self, type_: str, data: dict[str, Any] | None = None) -> Any:
        """Send one command and return its result."""
        message_id = self._next_id
        self._next_id += 1
        self._send({"id": message_id, "type": type_, **(data or {})})
        while True:
            reply = self._receive()
            if reply.get("id") != message_id or reply.get("type") != "result":
                continue
            if reply.get("success"):
                return reply.get("result")
            error = reply.get("error") or {}
            raise HAError(f"{type_}: {error.get('message', error)}")

    def first_event(self, type_: str, data: dict[str, Any] | None = None) -> Any:
        """Subscribe, return the first event, then unsubscribe."""
        message_id = self._next_id
        self._next_id += 1
        self._send({"id": message_id, "type": type_, **(data or {})})
        while True:
            reply = self._receive()
            if reply.get("id") != message_id:
                continue
            if reply.get("type") == "result" and not reply.get("success"):
                error = reply.get("error") or {}
                raise HAError(f"{type_}: {error.get('message', error)}")
            if reply.get("type") == "event":
                break
        self.command("unsubscribe_events", {"subscription": message_id})
        return reply.get("event")

    def close(self) -> None:
        try:
            self._sock.sendall(encode_frame(b"", _OP_CLOSE))
        except OSError:
            pass
        self._file.close()
        self._sock.close()

    def _handshake(self, host_header: str) -> None:
        key = base64.b64encode(os.urandom(16)).decode()
        self._sock.sendall(
            (
                "GET /api/websocket HTTP/1.1\r\n"
                f"Host: {host_header}\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                "Sec-WebSocket-Version: 13\r\n\r\n"
            ).encode()
        )
        status = self._file.readline().decode("latin-1").strip()
        headers = {}
        while True:
            line = self._file.readline().decode("latin-1")
            if line in ("\r\n", "\n", ""):
                break
            name, _, value = line.partition(":")
            headers[name.strip().lower()] = value.strip()
        if status.split(" ")[1:2] != ["101"]:
            raise HAError(f"WebSocket upgrade failed: {status or 'no reply'}")
        if headers.get("sec-websocket-accept") != accept_key(key):
            raise HAError("WebSocket upgrade failed: wrong Sec-WebSocket-Accept header")

    def _authenticate(self, token: str) -> None:
        hello = self._receive()
        if hello.get("type") != "auth_required":
            raise HAError(f"Unexpected WebSocket greeting: {hello.get('type')}")
        self._send({"type": "auth", "access_token": token})
        if self._receive().get("type") != "auth_ok":
            raise HAError("Home Assistant rejected the access token", 401)

    def _send(self, message: dict[str, Any]) -> None:
        self._sock.sendall(encode_frame(json.dumps(message).encode()))

    def _receive(self) -> dict[str, Any]:
        chunks: list[bytes] = []
        while True:
            fin, opcode, payload = read_frame(self._read_exact)
            if opcode == _OP_PING:
                self._sock.sendall(encode_frame(payload, _OP_PONG))
            elif opcode == _OP_CLOSE:
                raise HAError("Home Assistant closed the WebSocket connection")
            elif opcode in (_OP_TEXT, _OP_CONTINUATION):
                chunks.append(payload)
                if fin:
                    return json.loads(b"".join(chunks))

    def _read_exact(self, size: int) -> bytes:
        data = self._file.read(size)
        if len(data) != size:
            raise HAError("Home Assistant closed the WebSocket connection")
        return data


def tls_context() -> ssl.SSLContext:
    """TLS settings for a decoy reached over https: certificates checked, TLS 1.2 or newer."""
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    return context


def accept_key(key: str) -> str:
    """The Sec-WebSocket-Accept value a server must answer `key` with (RFC 6455)."""
    digest = hashlib.sha1((key + _WS_GUID).encode(), usedforsecurity=False).digest()
    return base64.b64encode(digest).decode()


def encode_frame(payload: bytes, opcode: int = _OP_TEXT, mask: bytes | None = None) -> bytes:
    """Build one final, masked client frame (clients must mask, RFC 6455 5.3)."""
    mask = os.urandom(4) if mask is None else mask
    header = bytearray([0x80 | opcode])
    length = len(payload)
    if length < 126:
        header.append(0x80 | length)
    elif length < 1 << 16:
        header.append(0x80 | 126)
        header += struct.pack("!H", length)
    else:
        header.append(0x80 | 127)
        header += struct.pack("!Q", length)
    return bytes(header) + mask + _apply_mask(payload, mask)


def read_frame(read: Callable[[int], bytes]) -> tuple[bool, int, bytes]:
    """Read one frame and return (final, opcode, payload)."""
    first, second = read(2)
    length = second & 0x7F
    if length == 126:
        (length,) = struct.unpack("!H", read(2))
    elif length == 127:
        (length,) = struct.unpack("!Q", read(8))
    mask = read(4) if second & 0x80 else b""
    payload = read(length)
    if mask:
        payload = _apply_mask(payload, mask)
    return bool(first & 0x80), first & 0x0F, payload


def _apply_mask(payload: bytes, mask: bytes) -> bytes:
    repeated = (mask * (len(payload) // 4 + 1))[: len(payload)]
    return (int.from_bytes(payload, "big") ^ int.from_bytes(repeated, "big")).to_bytes(
        len(payload), "big"
    )
