from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
import asyncio
import struct
import websockets

from .obj_io import MeshData

MAX_SIZE = 2 ** 32 - 1


class MessageType(Enum):
    LIST_ALL_1 = 20
    LIST_VISIBLE_1 = 22
    REFACET_SOME_1 = 26
    PUT_SOME_1 = 31
    HANDSHAKE_1 = 100


class FacetShapeType(Enum):
    ANY = 20500
    CUT = 20501
    CONVEX = 20502


@dataclass
class RefacetOptions:
    curve_chord_tolerance: float = 0.01
    curve_chord_angle: float = 0.35
    surface_plane_tolerance: float = 0.01
    surface_plane_angle: float = 0.35
    match_topology: bool = True
    max_sides: int = 3
    plane_angle: float = 0.0
    min_width: float = 0.0
    max_width: float = 0.0
    curve_chord_max: float = 0.0
    shape: FacetShapeType = FacetShapeType.CUT


class PlasticityClient:
    def __init__(self, server: str):
        self.server = server
        self.message_id = 0

    async def _send(self, websocket, message_type: MessageType, payload: bytes = b"") -> None:
        self.message_id += 1
        await websocket.send(struct.pack("<II", message_type.value, self.message_id) + payload)

    async def import_first_visible_mesh(self, options: RefacetOptions) -> MeshData:
        # TODO: parse LIST_VISIBLE response, choose object id, send REFACET, decode mesh.
        raise NotImplementedError("Plasticity LIST/REFACET decode is scaffolded but not implemented yet.")

    async def put_mesh(self, mesh: MeshData, filename: str, existing_stable_id: int = 0) -> tuple[int, int]:
        async with websockets.connect(f"ws://{self.server}", max_size=MAX_SIZE) as ws:
            await self._send(ws, MessageType.HANDSHAKE_1)
            await ws.recv()
            await self._put_some(ws, mesh, filename, existing_stable_id)
            response = await ws.recv()
            return self._decode_put_some_result(response)

    async def _put_some(self, ws, mesh: MeshData, filename: str, existing_stable_id: int) -> None:
        self.message_id += 1
        msg = struct.pack("<II", MessageType.PUT_SOME_1.value, self.message_id)
        msg += _str(filename)
        msg += struct.pack("<I", 0)  # groups
        msg += struct.pack("<I", 1)  # items
        msg += _str("zbrush-current-tool")
        msg += _str(mesh.name)
        msg += _str("")
        msg += struct.pack("<IQ", existing_stable_id, 0)  # existing id, KIND_MESH
        msg += struct.pack("<I", len(mesh.positions) // 3)
        msg += struct.pack(f"<{len(mesh.positions)}f", *mesh.positions)
        msg += struct.pack("<II", len(mesh.sizes), len(mesh.indices))
        msg += struct.pack(f"<{len(mesh.indices)}I", *mesh.indices)
        msg += struct.pack(f"<{len(mesh.sizes)}I", *mesh.sizes)
        await ws.send(msg)

    def _decode_put_some_result(self, message: bytes) -> tuple[int, int]:
        # TODO: fully decode response; return stable_id/version_id.
        if len(message) < 12:
            raise ValueError("PUT_SOME response too short")
        message_type, _message_id, code = struct.unpack_from("<III", message, 0)
        if message_type != MessageType.PUT_SOME_1.value:
            raise ValueError(f"Unexpected response type: {message_type}")
        if code != 200:
            raise RuntimeError(f"Plasticity PUT_SOME failed with code {code}")
        return 0, 0


def _str(value: str) -> bytes:
    raw = value.encode("utf-8")
    padding = (4 - (len(raw) % 4)) % 4
    return struct.pack("<I", len(raw)) + raw + (b"\x00" * padding)


def run(coro):
    return asyncio.run(coro)
