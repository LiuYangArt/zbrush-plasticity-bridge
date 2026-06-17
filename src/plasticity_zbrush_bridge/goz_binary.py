
from __future__ import annotations

import struct
from pathlib import Path

from .obj_io import MeshData

HEADER = b"GoZb 1.0 ZBrush GoZ Binary"
HEADER_PADDING = b"......"
TAG_OBJECT = 0x00000001
TAG_NAME = b"\x89\x13\x00\x00"
TAG_VERTICES = b"\x11\x27\x00\x00"
TAG_FACES = b"\x21\x4e\x00\x00"
END_TAG = b"\x00\x00\x00\x00"
TRIANGLE_SENTINEL = 0xFFFFFFFF


def write_goz(path: Path, mesh: MeshData) -> None:
    _validate_mesh(mesh)
    path.parent.mkdir(parents=True, exist_ok=True)
    object_name = f"GoZMesh_{mesh.name}".encode("utf-8")
    vertex_count = len(mesh.positions) // 3
    face_count = len(mesh.sizes)

    with path.open("wb") as handle:
        handle.write(HEADER)
        handle.write(HEADER_PADDING)
        handle.write(struct.pack("<IIQ", TAG_OBJECT, len(object_name) + 16, 1))
        handle.write(object_name)
        handle.write(TAG_NAME)
        handle.write(struct.pack("<IQI", 20, 1, 0))
        handle.write(TAG_VERTICES)
        handle.write(struct.pack("<IQ", vertex_count * 3 * 4 + 16, vertex_count))
        handle.write(struct.pack(f"<{len(mesh.positions)}f", *mesh.positions))
        handle.write(TAG_FACES)
        handle.write(struct.pack("<IQ", face_count * 4 * 4 + 16, face_count))
        offset = 0
        for size in mesh.sizes:
            face = mesh.indices[offset : offset + size]
            offset += size
            if size == 3:
                handle.write(struct.pack("<4I", face[0], face[1], face[2], TRIANGLE_SENTINEL))
            elif size == 4:
                handle.write(struct.pack("<4I", face[0], face[1], face[2], face[3]))
            else:
                raise ValueError(f"GoZ only supports triangle and quad faces; got {size} in {path}")
        handle.write(b"\x00" * 16)


def read_goz(path: Path) -> MeshData:
    data = path.read_bytes()
    offset = _read_header(data, path)
    tag, offset = _u32(data, offset, path)
    if tag != TAG_OBJECT:
        raise ValueError(f"Expected GoZ object tag in {path}, got {tag:#x}")
    section_size, offset = _u32(data, offset, path)
    _object_count, offset = _u64(data, offset, path)
    name_length = section_size - 16
    if name_length <= 0:
        raise ValueError(f"Invalid GoZ object name section size {section_size} in {path}")
    raw_name = _slice(data, offset, name_length, path)
    offset += name_length
    name = raw_name.decode("utf-8", errors="replace").rstrip("\x00")
    if name.startswith("GoZMesh_"):
        name = name[len("GoZMesh_") :]

    positions: list[float] = []
    indices: list[int] = []
    sizes: list[int] = []

    while offset + 4 <= len(data):
        tag_bytes = _slice(data, offset, 4, path)
        offset += 4
        if tag_bytes == END_TAG:
            break
        section_size, offset = _u32(data, offset, path)
        count, offset = _u64(data, offset, path)
        payload_size = section_size - 16
        if payload_size < 0:
            raise ValueError(f"Invalid GoZ section size {section_size} for tag {tag_bytes!r} in {path}")

        if tag_bytes == TAG_NAME:
            offset += payload_size
        elif tag_bytes == TAG_VERTICES:
            expected = count * 3 * 4
            if payload_size < expected:
                raise ValueError(f"GoZ vertices payload too short in {path}: {payload_size} < {expected}")
            positions = list(struct.unpack_from(f"<{count * 3}f", data, offset))
            offset += payload_size
        elif tag_bytes == TAG_FACES:
            expected = count * 4 * 4
            if payload_size < expected:
                raise ValueError(f"GoZ faces payload too short in {path}: {payload_size} < {expected}")
            for _ in range(count):
                v1, v2, v3, v4 = struct.unpack_from("<4I", data, offset)
                offset += 16
                if v4 == TRIANGLE_SENTINEL:
                    indices.extend([v1, v2, v3])
                    sizes.append(3)
                elif v4 == 0:
                    indices.extend([0, v1, v2, v3])
                    sizes.append(4)
                else:
                    indices.extend([v1, v2, v3, v4])
                    sizes.append(4)
            offset += payload_size - expected
        else:
            offset += payload_size

    if not positions or not indices:
        raise ValueError(f"GoZ has no usable mesh data: {path}")
    return MeshData(name=name or path.stem, positions=positions, indices=indices, sizes=sizes)


def _validate_mesh(mesh: MeshData) -> None:
    if len(mesh.positions) % 3 != 0:
        raise ValueError(f"Mesh positions length is not divisible by 3: {len(mesh.positions)}")
    if sum(mesh.sizes) != len(mesh.indices):
        raise ValueError(f"Mesh face sizes do not match index count: {sum(mesh.sizes)} != {len(mesh.indices)}")
    vertex_count = len(mesh.positions) // 3
    for index in mesh.indices:
        if index < 0 or index >= vertex_count:
            raise ValueError(f"Mesh index {index} out of range for {vertex_count} vertices")
    unsupported = [size for size in mesh.sizes if size not in (3, 4)]
    if unsupported:
        raise ValueError(f"GoZ only supports triangle and quad faces; got {unsupported}")


def _read_header(data: bytes, path: Path) -> int:
    expected = HEADER + HEADER_PADDING
    if not data.startswith(expected):
        raise ValueError(f"Not a supported GoZ binary file: {path}")
    return len(expected)


def _slice(data: bytes, offset: int, size: int, path: Path) -> bytes:
    end = offset + size
    if end > len(data):
        raise ValueError(f"Unexpected end of GoZ file {path} at offset {offset}, need {size} bytes")
    return data[offset:end]


def _u32(data: bytes, offset: int, path: Path) -> tuple[int, int]:
    return struct.unpack("<I", _slice(data, offset, 4, path))[0], offset + 4


def _u64(data: bytes, offset: int, path: Path) -> tuple[int, int]:
    return struct.unpack("<Q", _slice(data, offset, 8, path))[0], offset + 8
