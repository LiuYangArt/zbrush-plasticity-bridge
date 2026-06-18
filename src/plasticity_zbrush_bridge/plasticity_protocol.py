from __future__ import annotations

import asyncio
import logging
import struct
from dataclasses import dataclass
from enum import Enum
from typing import Any

import websockets

from .obj_io import MeshData

MAX_SIZE = 2**32 - 1
KIND_MESH = 0
KIND_SUBD = 1
SUBD_MERGE_PATCHES = 1 << 9
DEFAULT_PUT_OPTIONS = KIND_SUBD | SUBD_MERGE_PATCHES
OBJECT_SOLID = 0
OBJECT_SHEET = 1


class MessageType(Enum):
    ADD_1 = 1
    UPDATE_1 = 2
    DELETE_1 = 3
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


@dataclass
class ImportResult:
    mesh: MeshData
    filename: str
    stable_id: int
    version_id: int


class PlasticityClient:
    def __init__(self, server: str):
        self.server = server
        self.message_id = 0
        self.supported_messages: set[int] = set()

    async def _send(self, websocket: Any, message_type: MessageType, payload: bytes = b"") -> None:
        self.message_id += 1
        await websocket.send(struct.pack("<II", message_type.value, self.message_id) + payload)

    async def import_first_visible_mesh(self, options: RefacetOptions) -> ImportResult:
        async with websockets.connect(f"ws://{self.server}", max_size=MAX_SIZE) as ws:
            await self._handshake(ws)
            filename, objects = await self._list_mesh_objects(ws, MessageType.LIST_VISIBLE_1)
            if not objects:
                logging.info("LIST_VISIBLE_1 returned no mesh objects; falling back to LIST_ALL_1")
                filename, objects = await self._list_mesh_objects(ws, MessageType.LIST_ALL_1)
            if not objects:
                raise RuntimeError("Plasticity returned no visible or available mesh objects")
            if len(objects) > 1:
                logging.info("Plasticity returned %s objects; first version imports only the first one", len(objects))
            selected = objects[0]
            result = await self._refacet_some(ws, filename, [selected["id"]], options)
            if not result:
                raise RuntimeError(f"REFACET_SOME_1 returned no mesh for object {selected['id']}")
            return result[0]

    async def put_mesh(self, mesh: MeshData, filename: str, existing_stable_id: int = 0) -> tuple[int, int]:
        async with websockets.connect(f"ws://{self.server}", max_size=MAX_SIZE) as ws:
            await self._handshake(ws)
            await self._put_some(ws, mesh, filename, existing_stable_id)
            response = await ws.recv()
            return self._decode_put_some_result(response)

    async def _handshake(self, ws: Any) -> None:
        await self._send(ws, MessageType.HANDSHAKE_1)
        response = await ws.recv()
        msg_type, _msg_id, offset = _header(response)
        if msg_type != MessageType.HANDSHAKE_1.value:
            raise ValueError(f"Unexpected handshake response type: {msg_type}")
        count, offset = _u32(response, offset)
        self.supported_messages = set()
        for _ in range(count):
            msg, offset = _u32(response, offset)
            self.supported_messages.add(msg)
        logging.info("Plasticity handshake supported_messages=%s", sorted(self.supported_messages))

    async def _list_mesh_objects(self, ws: Any, message_type: MessageType) -> tuple[str, list[dict[str, Any]]]:
        await self._send(ws, message_type)
        response = await ws.recv()
        msg_type, _msg_id, offset = _header(response)
        if msg_type != message_type.value:
            raise ValueError(f"Unexpected list response type: {msg_type}")
        code, offset = _u32(response, offset)
        if code != 200:
            raise RuntimeError(f"{message_type.name} failed with code {code}")
        filename, objects = self._decode_transaction(response, offset)
        mesh_objects = [o for o in objects if o["type"] in (OBJECT_SOLID, OBJECT_SHEET)]
        logging.info("%s returned filename=%r mesh_objects=%s", message_type.name, filename, len(mesh_objects))
        return filename, mesh_objects

    async def _refacet_some(self, ws: Any, filename: str, object_ids: list[int], options: RefacetOptions) -> list[ImportResult]:
        payload = _str(filename)
        payload += struct.pack("<I", len(object_ids))
        payload += struct.pack(f"<{len(object_ids)}I", *object_ids)
        payload += struct.pack("<IffffIIffffI", 1, options.curve_chord_tolerance, options.curve_chord_angle, options.surface_plane_tolerance, options.surface_plane_angle, 1 if options.match_topology else 0, options.max_sides, options.plane_angle, options.min_width, options.max_width, options.curve_chord_max, options.shape.value)
        await self._send(ws, MessageType.REFACET_SOME_1, payload)
        response = await ws.recv()
        return self._decode_refacet_result(response)

    async def _put_some(self, ws: Any, mesh: MeshData, filename: str, existing_stable_id: int) -> None:
        vertex_count = len(mesh.positions) // 3
        face_count = len(mesh.sizes)
        index_count = len(mesh.indices)
        msg = _str(filename)
        msg += struct.pack("<I", 0)  # groups
        msg += struct.pack("<I", 1)  # items
        msg += _str("zbrush-current-tool")
        msg += _str(mesh.name)
        msg += _str("")
        msg += struct.pack("<IQ", existing_stable_id, DEFAULT_PUT_OPTIONS)
        msg += struct.pack("<I", vertex_count)
        msg += struct.pack(f"<{len(mesh.positions)}f", *mesh.positions)
        msg += struct.pack("<II", face_count, index_count)
        msg += struct.pack(f"<{index_count}I", *mesh.indices)
        msg += struct.pack(f"<{face_count}I", *mesh.sizes)
        logging.info(
            "PUT_SOME_1 sending filename=%r mesh=%r existing_stable_id=%s options=%s vertices=%s faces=%s indices=%s payload_bytes=%s",
            filename,
            mesh.name,
            existing_stable_id,
            DEFAULT_PUT_OPTIONS,
            vertex_count,
            face_count,
            index_count,
            len(msg),
        )
        await self._send(ws, MessageType.PUT_SOME_1, msg)

    def _decode_transaction(self, message: bytes, offset: int) -> tuple[str, list[dict[str, Any]]]:
        filename, offset = _read_str(message, offset)
        _file_version, offset = _u32(message, offset)
        item_count, offset = _u32(message, offset)
        objects: list[dict[str, Any]] = []
        for _ in range(item_count):
            item_length, offset = _u32(message, offset)
            item = message[offset : offset + item_length]
            offset += item_length
            objects.extend(_decode_message_item(item))
        return filename, objects

    def _decode_refacet_result(self, message: bytes) -> list[ImportResult]:
        msg_type, _msg_id, offset = _header(message)
        if msg_type != MessageType.REFACET_SOME_1.value:
            raise ValueError(f"Unexpected refacet response type: {msg_type}")
        code, offset = _u32(message, offset)
        if code != 200:
            raise RuntimeError(f"Plasticity REFACET_SOME failed with code {code}")
        filename, offset = _read_str(message, offset)
        _file_version, offset = _u32(message, offset)
        item_count, offset = _u32(message, offset)
        results: list[ImportResult] = []
        for index in range(item_count):
            stable_id, offset = _u32(message, offset)
            version_id, offset = _u32(message, offset)
            face_facets, offset = _i32_array(message, offset)
            positions, offset = _f32_array(message, offset)
            indices, offset = _i32_array(message, offset)
            _normals, offset = _f32_array(message, offset)
            _groups, offset = _i32_array(message, offset)
            _face_ids, offset = _i32_array(message, offset)
            sizes = _sizes_from_face_facets(face_facets, len(indices))
            mesh = MeshData(name=f"plasticity_{stable_id or index}", positions=positions, indices=indices, sizes=sizes)
            results.append(ImportResult(mesh=mesh, filename=filename, stable_id=stable_id, version_id=version_id))
        logging.info("REFACET_SOME_1 returned %s mesh item(s)", len(results))
        return results

    def _decode_put_some_result(self, message: bytes) -> tuple[int, int]:
        msg_type, _msg_id, offset = _header(message)
        if msg_type != MessageType.PUT_SOME_1.value:
            raise ValueError(f"Unexpected PUT_SOME response type: {msg_type}")
        code, offset = _u32(message, offset)
        group_count, offset = _u32(message, offset)
        for _ in range(group_count):
            _group_key, offset = _read_str(message, offset)
            _group_id, offset = _u32(message, offset)
        item_count, offset = _u32(message, offset)
        items = []
        for _ in range(item_count):
            blender_id, offset = _read_str(message, offset)
            stable_id, offset = _u32(message, offset)
            version_id, offset = _u32(message, offset)
            items.append((blender_id, stable_id, version_id))
        if code != 200:
            raise RuntimeError(f"Plasticity PUT_SOME failed with code {code}")
        if not items:
            raise RuntimeError("Plasticity PUT_SOME succeeded but returned no item ids")
        invalid_items = [item for item in items if item[1] == 0 or item[2] == 0]
        if invalid_items:
            raise RuntimeError(f"Plasticity PUT_SOME returned invalid item ids: {invalid_items}")
        logging.info("PUT_SOME_1 returned items=%s", items)
        return items[0][1], items[0][2]


def _decode_message_item(item: bytes) -> list[dict[str, Any]]:
    msg_type, offset = _u32(item, 0)
    if msg_type == MessageType.ADD_1.value or msg_type == MessageType.UPDATE_1.value:
        return _decode_objects(item, offset)
    if msg_type == MessageType.DELETE_1.value:
        return []
    raise ValueError(f"Unexpected transaction item type: {msg_type}")


def _decode_objects(buffer: bytes, offset: int) -> list[dict[str, Any]]:
    count, offset = _u32(buffer, offset)
    objects = []
    for _ in range(count):
        object_type, offset = _u32(buffer, offset)
        object_id, offset = _u32(buffer, offset)
        version_id, offset = _u32(buffer, offset)
        parent_id, offset = _i32(buffer, offset)
        material_id, offset = _i32(buffer, offset)
        flags, offset = _u32(buffer, offset)
        name, offset = _read_str(buffer, offset)
        if object_type in (OBJECT_SOLID, OBJECT_SHEET):
            _vertices, offset = _f32_triplets(buffer, offset)
            _faces, offset = _i32_triplets(buffer, offset)
            _normals, offset = _f32_triplets(buffer, offset)
            _groups, offset = _i32_array(buffer, offset)
            _face_ids, offset = _i32_array(buffer, offset)
        objects.append({"type": object_type, "id": object_id, "version": version_id, "parent_id": parent_id, "material_id": material_id, "flags": flags, "name": name})
    return objects


def _header(message: bytes) -> tuple[int, int, int]:
    if len(message) < 8:
        raise ValueError("Plasticity response too short")
    msg_type, msg_id = struct.unpack_from("<II", message, 0)
    return msg_type, msg_id, 8


def _u32(message: bytes, offset: int) -> tuple[int, int]:
    return struct.unpack_from("<I", message, offset)[0], offset + 4


def _i32(message: bytes, offset: int) -> tuple[int, int]:
    return struct.unpack_from("<i", message, offset)[0], offset + 4


def _read_str(message: bytes, offset: int) -> tuple[str, int]:
    length, offset = _u32(message, offset)
    raw = message[offset : offset + length]
    offset += length + ((4 - (length % 4)) % 4)
    return raw.decode("utf-8"), offset


def _i32_array(message: bytes, offset: int) -> tuple[list[int], int]:
    count, offset = _u32(message, offset)
    if count == 0:
        return [], offset
    values = list(struct.unpack_from(f"<{count}i", message, offset))
    return values, offset + count * 4


def _sizes_from_face_facets(face_facets: list[int], index_count: int) -> list[int]:
    if not face_facets:
        if index_count % 3 != 0:
            raise ValueError(f"Triangulated refacet index count is not divisible by 3: {index_count}")
        return [3] * (index_count // 3)
    sizes: list[int] = []
    start = 0
    for i in range(1, len(face_facets)):
        if face_facets[i] != face_facets[i - 1]:
            sizes.append(i - start)
            start = i
    sizes.append(len(face_facets) - start)
    if sum(sizes) != index_count:
        raise ValueError(f"Refacet face metadata length {sum(sizes)} does not match index count {index_count}")
    return sizes


def _f32_array(message: bytes, offset: int) -> tuple[list[float], int]:
    count, offset = _u32(message, offset)
    if count == 0:
        return [], offset
    values = list(struct.unpack_from(f"<{count}f", message, offset))
    return values, offset + count * 4


def _f32_triplets(message: bytes, offset: int) -> tuple[list[float], int]:
    count, offset = _u32(message, offset)
    total = count * 3
    if total == 0:
        return [], offset
    values = list(struct.unpack_from(f"<{total}f", message, offset))
    return values, offset + total * 4


def _i32_triplets(message: bytes, offset: int) -> tuple[list[int], int]:
    count, offset = _u32(message, offset)
    total = count * 3
    if total == 0:
        return [], offset
    values = list(struct.unpack_from(f"<{total}i", message, offset))
    return values, offset + total * 4


def _str(value: str) -> bytes:
    raw = value.encode("utf-8")
    padding = (4 - (len(raw) % 4)) % 4
    return struct.pack("<I", len(raw)) + raw + (b"\x00" * padding)


def run(coro):
    return asyncio.run(coro)
