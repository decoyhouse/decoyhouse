# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 Taofeek
"""Tests for the Home Assistant client's WebSocket code, against a fake server."""

from __future__ import annotations

import io
import json
import socket
import ssl
import struct
import threading

import pytest

from decoyhouse import ha


def server_frame(payload: bytes, opcode: int = 0x1, final: bool = True) -> bytes:
    """A frame as a server sends it: never masked."""
    header = bytearray([(0x80 if final else 0) | opcode])
    if len(payload) < 126:
        header.append(len(payload))
    elif len(payload) < 1 << 16:
        header.append(126)
        header += struct.pack("!H", len(payload))
    else:
        header.append(127)
        header += struct.pack("!Q", len(payload))
    return bytes(header) + payload


def test_accept_key_matches_the_rfc_example():
    # RFC 6455, section 1.3.
    assert ha.accept_key("dGhlIHNhbXBsZSBub25jZQ==") == "s3pPLMBiTxaQ9kYGzzhZRbK+xOo="


@pytest.mark.parametrize("size", [0, 1, 125, 126, 65535, 65536, 70000])
def test_client_frames_round_trip(size):
    payload = bytes(range(256)) * (size // 256) + bytes(range(size % 256))
    frame = ha.encode_frame(payload, mask=b"\x01\x02\x03\x04")
    assert frame[1] & 0x80, "client frames must be masked"
    final, opcode, decoded = ha.read_frame(io.BytesIO(frame).read)
    assert (final, opcode, decoded) == (True, 0x1, payload)


def test_tls_checks_certificates_and_needs_tls_1_2():
    context = ha.tls_context()
    assert context.minimum_version >= ssl.TLSVersion.TLSv1_2
    assert context.check_hostname
    assert context.verify_mode == ssl.CERT_REQUIRED


def test_masking_hides_the_payload():
    frame = ha.encode_frame(b'{"type": "auth"}', mask=b"\xaa\xbb\xcc\xdd")
    assert b"auth" not in frame


class FakeHomeAssistant:
    """Accepts one WebSocket connection and plays a scripted conversation."""

    def __init__(self, conversation, upgrade_status="101 Switching Protocols"):
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.url = f"http://127.0.0.1:{self.listener.getsockname()[1]}"
        self.received: list[tuple[int, bytes]] = []
        self.conversation = conversation
        self.upgrade_status = upgrade_status
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    def _serve(self):
        conn, _ = self.listener.accept()
        with conn, conn.makefile("rb") as reader:
            request = b""
            while not request.endswith(b"\r\n\r\n"):
                request += reader.readline()
            key = next(
                line.split(b":", 1)[1].strip().decode()
                for line in request.split(b"\r\n")
                if line.lower().startswith(b"sec-websocket-key:")
            )
            conn.sendall(
                (
                    f"HTTP/1.1 {self.upgrade_status}\r\nUpgrade: websocket\r\n"
                    f"Connection: Upgrade\r\nSec-WebSocket-Accept: {ha.accept_key(key)}\r\n\r\n"
                ).encode()
            )

            def receive():
                _final, opcode, payload = ha.read_frame(reader.read)
                self.received.append((opcode, payload))
                return json.loads(payload) if opcode == 0x1 else None

            try:
                self.conversation(conn, receive)
                while True:  # collect whatever the client still sends, like pong and close
                    receive()
            except (ValueError, OSError, struct.error):
                pass

    def close(self):
        self.thread.join(timeout=5)
        self.listener.close()


def send(conn, message, **frame):
    conn.sendall(server_frame(json.dumps(message).encode(), **frame))


def authenticate(conn, receive):
    send(conn, {"type": "auth_required", "ha_version": "2026.11.3"})
    assert receive() == {"type": "auth", "access_token": "secret-token"}
    send(conn, {"type": "auth_ok"})


def test_websocket_command_handles_pings_events_and_fragments():
    def conversation(conn, receive):
        authenticate(conn, receive)
        command = receive()
        assert command == {"id": 1, "type": "auth/long_lived_access_token", "lifespan": 3650}
        conn.sendall(server_frame(b"are-you-there", opcode=0x9))
        send(conn, {"id": 99, "type": "event", "event": {}})
        reply = json.dumps({"id": 1, "type": "result", "success": True, "result": "new-token"})
        middle = len(reply) // 2
        conn.sendall(server_frame(reply[:middle].encode(), final=False))
        conn.sendall(server_frame(reply[middle:].encode(), opcode=0x0))

    server = FakeHomeAssistant(conversation)
    with ha.WebSocket(server.url, "secret-token", timeout=5) as ws:
        result = ws.command("auth/long_lived_access_token", {"lifespan": 3650})
    server.close()
    assert result == "new-token"
    assert (0xA, b"are-you-there") in server.received, "a ping must be answered with a pong"
    assert server.received[-1][0] == 0x8, "closing must send a close frame"


def test_websocket_command_errors_raise():
    def conversation(conn, receive):
        authenticate(conn, receive)
        receive()
        send(conn, {"id": 1, "type": "result", "success": False, "error": {"message": "nope"}})

    server = FakeHomeAssistant(conversation)
    with (
        ha.WebSocket(server.url, "secret-token", timeout=5) as ws,
        pytest.raises(ha.HAError, match="nope"),
    ):
        ws.command("config/area_registry/list")
    server.close()


def test_websocket_rejected_token():
    def conversation(conn, receive):
        send(conn, {"type": "auth_required"})
        receive()
        send(conn, {"type": "auth_invalid", "message": "Invalid access token"})

    server = FakeHomeAssistant(conversation)
    with pytest.raises(ha.HAError) as error:
        ha.WebSocket(server.url, "secret-token", timeout=5)
    server.close()
    assert error.value.status == 401


def test_websocket_failed_upgrade():
    server = FakeHomeAssistant(lambda conn, receive: None, upgrade_status="403 Forbidden")
    with pytest.raises(ha.HAError, match="upgrade failed"):
        ha.WebSocket(server.url, "secret-token", timeout=5)
    server.close()


def test_rest_errors_name_the_problem():
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    listener.close()  # nothing listens on this port now
    with pytest.raises(ha.HAError, match="Can't reach Home Assistant"):
        ha.HomeAssistant(f"http://127.0.0.1:{port}", timeout=2).get("/api/")


def test_client_ids_stay_on_the_decoy():
    client_id, redirect_uri = ha.client_ids("http://127.0.0.1:8124/")
    assert client_id == "http://127.0.0.1:8124/"
    assert redirect_uri.startswith(client_id)
