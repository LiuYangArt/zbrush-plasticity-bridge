from __future__ import annotations

from .obj_io import MeshData


def plasticity_to_zbrush_mesh(mesh: MeshData) -> MeshData:
    """Convert Plasticity Z-up mesh coordinates to ZBrush display space without mirroring."""
    return _map_positions(mesh, _plasticity_to_zbrush)


def zbrush_to_plasticity_mesh(mesh: MeshData) -> MeshData:
    """Convert ZBrush display-space mesh coordinates back to Plasticity Z-up without mirroring."""
    return _map_positions(mesh, _zbrush_to_plasticity)


def _map_positions(mesh: MeshData, convert) -> MeshData:
    if len(mesh.positions) % 3 != 0:
        raise ValueError(f"Mesh positions length is not divisible by 3: {len(mesh.positions)}")
    positions: list[float] = []
    for i in range(0, len(mesh.positions), 3):
        positions.extend(convert(mesh.positions[i], mesh.positions[i + 1], mesh.positions[i + 2]))
    return MeshData(
        name=mesh.name,
        positions=positions,
        indices=list(mesh.indices),
        sizes=list(mesh.sizes),
    )


def _plasticity_to_zbrush(x: float, y: float, z: float) -> tuple[float, float, float]:
    """Map Plasticity +Z to ZBrush -Y while preserving handedness."""
    return x, -z, y


def _zbrush_to_plasticity(x: float, y: float, z: float) -> tuple[float, float, float]:
    """Inverse of _plasticity_to_zbrush."""
    return x, z, -y
