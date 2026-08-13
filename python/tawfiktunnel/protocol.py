"""
TawfikTunnel wire protocol.

A single TCP connection (optionally wrapped in TLS) carries length-prefixed
frames between the client and the server:

    +--------------+--------+------------------+
    | length (4B)  | type   | payload          |
    | big endian   | 1 byte | length - 1 bytes |
    +--------------+--------+------------------+

`length` counts the type byte plus the payload.

Handshake frames (HELLO / HELLO_OK / HELLO_ERR) carry JSON payloads.
Stream frames (DATA / END) carry an 8-byte stream id followed by raw bytes.
Every multiplexed public connection is one stream.
"""

import asyncio
import json
import os
import struct

# --- Frame types ---------------------------------------------------------
HELLO = 0x01  # client -> server: request a tunnel
HELLO_OK = 0x02  # server -> client: tunnel granted
HELLO_ERR = 0x03  # server -> client: refused (auth, subdomain in use, ...)
DATA = 0x04  # both ways: stream payload
END = 0x05  # both ways: stream finished / closed
PING = 0x06  # keepalive
PONG = 0x07  # keepalive reply

TYPE_NAMES = {
    HELLO: "HELLO",
    HELLO_OK: "HELLO_OK",
    HELLO_ERR: "HELLO_ERR",
    DATA: "DATA",
    END: "END",
    PING: "PING",
    PONG: "PONG",
}

PROTOCOL_VERSION = 1
STREAM_ID_LEN = 8
MAX_FRAME = 8 * 1024 * 1024  # 8 MiB guard against bogus lengths
CHUNK = 64 * 1024
PING_INTERVAL = 25.0


class ProtocolError(Exception):
    """Malformed frame or unexpected message."""


def new_stream_id() -> bytes:
    """A random 8-byte stream identifier."""
    return os.urandom(STREAM_ID_LEN)


def sid_str(sid: bytes) -> str:
    """Short readable form of a stream id, for logs."""
    return sid.hex()[:8]


# --- Encoding ------------------------------------------------------------
def encode(msg_type: int, payload: bytes = b"") -> bytes:
    """Frame a message."""
    return struct.pack(">IB", len(payload) + 1, msg_type) + payload


def encode_json(msg_type: int, obj) -> bytes:
    return encode(msg_type, json.dumps(obj).encode("utf-8"))


def encode_stream(msg_type: int, sid: bytes, data: bytes = b"") -> bytes:
    if len(sid) != STREAM_ID_LEN:
        raise ProtocolError("bad stream id length")
    return encode(msg_type, sid + data)


# --- Decoding ------------------------------------------------------------
async def read_frame(reader: asyncio.StreamReader):
    """
    Read one frame. Returns (type, payload).
    Raises asyncio.IncompleteReadError at clean EOF, ProtocolError if malformed.
    """
    header = await reader.readexactly(4)
    (length,) = struct.unpack(">I", header)
    if length < 1 or length > MAX_FRAME:
        raise ProtocolError(f"invalid frame length {length}")
    body = await reader.readexactly(length)
    return body[0], body[1:]


def split_stream(payload: bytes):
    """Split a DATA/END payload into (stream_id, data)."""
    if len(payload) < STREAM_ID_LEN:
        raise ProtocolError("stream frame too short")
    return payload[:STREAM_ID_LEN], payload[STREAM_ID_LEN:]


def decode_json(payload: bytes):
    try:
        return json.loads(payload.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ProtocolError(f"invalid JSON payload: {exc}") from exc


class FrameWriter:
    """
    Serialises writes to a StreamWriter so frames from concurrent tasks never
    interleave.
    """

    def __init__(self, writer: asyncio.StreamWriter):
        self._writer = writer
        self._lock = asyncio.Lock()

    async def send(self, frame: bytes) -> None:
        async with self._lock:
            self._writer.write(frame)
            await self._writer.drain()

    def close(self) -> None:
        try:
            self._writer.close()
        except Exception:
            pass

    @property
    def raw(self) -> asyncio.StreamWriter:
        return self._writer
