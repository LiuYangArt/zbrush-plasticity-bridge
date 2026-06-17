from dataclasses import dataclass
from pathlib import Path


@dataclass
class MeshData:
    name: str
    positions: list[float]
    indices: list[int]
    sizes: list[int]


def read_obj(path: Path) -> MeshData:
    positions: list[float] = []
    indices: list[int] = []
    sizes: list[int] = []
    name = path.stem

    for raw in path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split()
        if parts[0] == "o" and len(parts) > 1:
            name = " ".join(parts[1:])
        elif parts[0] == "v" and len(parts) >= 4:
            positions.extend(float(v) for v in parts[1:4])
        elif parts[0] == "f" and len(parts) >= 4:
            face = []
            for token in parts[1:]:
                vertex_token = token.split("/", 1)[0]
                face.append(int(vertex_token) - 1)
            indices.extend(face)
            sizes.append(len(face))

    if not positions or not indices:
        raise ValueError(f"OBJ has no usable mesh data: {path}")
    return MeshData(name=name, positions=positions, indices=indices, sizes=sizes)


def write_obj(path: Path, mesh: MeshData) -> None:
    lines = [f"o {mesh.name}"]
    for i in range(0, len(mesh.positions), 3):
        lines.append(f"v {mesh.positions[i]} {mesh.positions[i + 1]} {mesh.positions[i + 2]}")
    offset = 0
    for size in mesh.sizes:
        face = mesh.indices[offset:offset + size]
        lines.append("f " + " ".join(str(index + 1) for index in face))
        offset += size
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
