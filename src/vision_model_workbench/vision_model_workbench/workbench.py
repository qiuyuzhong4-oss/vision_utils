from __future__ import annotations

import argparse
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

from .urdf_audit import (
    IDENTITY,
    Transform,
    compose,
    invert,
    matrix_to_rpy,
    parse_vector,
    read_urdf_xml,
    rpy_to_matrix,
    strip_tag,
)


class WorkbenchError(RuntimeError):
    pass


SEMANTIC_FRAME_PATTERN = re.compile(r"^[A-Za-z][A-Za-z0-9_]*$")


@dataclass(frozen=True)
class MeshRef:
    filename: str
    resolved_path: Path | None
    xyz: tuple[float, float, float]
    rpy: tuple[float, float, float]


@dataclass(frozen=True)
class LinkModel:
    name: str
    visuals: tuple[MeshRef, ...]
    collisions: tuple[MeshRef, ...]


@dataclass(frozen=True)
class JointModel:
    name: str
    joint_type: str
    parent: str
    child: str
    origin: Transform
    axis: tuple[float, float, float]
    lower: float | None
    upper: float | None


@dataclass(frozen=True)
class RobotModel:
    name: str
    links: dict[str, LinkModel]
    joints: tuple[JointModel, ...]
    roots: tuple[str, ...]


@dataclass(frozen=True)
class WorkbenchConfig:
    path: Path
    raw: dict[str, Any]
    package_name: str
    package_dir: Path
    urdf_path: Path
    expand_xacro: bool
    xacro_args: tuple[str, ...]
    package_paths: dict[str, Path]
    base: dict[str, Any]
    joint_positions: dict[str, float]
    frames: tuple[dict[str, Any], ...]
    frames_output: Path
    index_output: Path
    round_digits: int


def _mapping(value: Any, label: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise WorkbenchError(f"{label} must be a YAML mapping")
    return value


def _resolve_path(value: str, base: Path) -> Path:
    path = Path(value).expanduser()
    return path if path.is_absolute() else (base / path).resolve()


def load_config(path: Path) -> WorkbenchConfig:
    path = path.expanduser().resolve()
    if not path.is_file():
        raise WorkbenchError(f"config file not found: {path}")
    raw_value = yaml.safe_load(path.read_text(encoding="utf-8"))
    raw = _mapping(raw_value, "config")
    if raw.get("schema_version") != 1:
        raise WorkbenchError("schema_version must be 1")

    model = _mapping(raw.get("model"), "model")
    package_name = str(model.get("package_name", "")).strip()
    package_dir_value = str(model.get("package_dir", "")).strip()
    urdf_value = str(model.get("urdf", "")).strip()
    if not package_name or not package_dir_value or not urdf_value:
        raise WorkbenchError("model.package_name, model.package_dir and model.urdf are required")

    package_dir = _resolve_path(package_dir_value, path.parent)
    urdf_path = _resolve_path(urdf_value, package_dir)
    package_paths = {package_name: package_dir}
    for name, value in _mapping(model.get("package_paths", {}), "model.package_paths").items():
        package_paths[str(name)] = _resolve_path(str(value), path.parent)

    base_cfg = _mapping(raw.get("base"), "base")
    if not str(base_cfg.get("source_link", "")).strip():
        raise WorkbenchError("base.source_link is required")
    base_cfg.setdefault("frame_name", "base_link")
    base_cfg.setdefault("local_offset", {})
    if not SEMANTIC_FRAME_PATTERN.fullmatch(str(base_cfg["frame_name"])):
        raise WorkbenchError(
            "base.frame_name must start with a letter and contain only letters, digits and underscores"
        )

    joints_cfg = _mapping(raw.get("joint_positions", {}), "joint_positions")
    try:
        joint_positions = {str(name): float(value) for name, value in joints_cfg.items()}
    except (TypeError, ValueError) as exc:
        raise WorkbenchError(f"joint_positions values must be numeric: {exc}") from exc

    frame_values = raw.get("frames", [])
    if not isinstance(frame_values, list):
        raise WorkbenchError("frames must be a YAML list")
    frames: list[dict[str, Any]] = []
    names: set[str] = set()
    for index, value in enumerate(frame_values):
        frame = _mapping(value, f"frames[{index}]")
        if not frame.get("enabled", True):
            continue
        name = str(frame.get("frame_name", "")).strip()
        source_link = str(frame.get("source_link", "")).strip()
        if not name or not source_link:
            raise WorkbenchError(f"frames[{index}] needs frame_name and source_link")
        if not SEMANTIC_FRAME_PATTERN.fullmatch(name):
            raise WorkbenchError(
                f"invalid semantic frame name {name!r}; use letters, digits and underscores"
            )
        if name in names:
            raise WorkbenchError(f"duplicate semantic frame name: {name}")
        names.add(name)
        frame.setdefault("local_offset", {})
        frames.append(frame)

    output = _mapping(raw.get("output", {}), "output")
    frames_output = _resolve_path(
        str(output.get("frames_yaml", "../generated/frames.yaml")), path.parent
    )
    index_output = _resolve_path(
        str(output.get("component_index_json", "../generated/component_index.json")),
        path.parent,
    )
    round_digits = int(output.get("round_digits", 9))
    if not 0 <= round_digits <= 15:
        raise WorkbenchError("output.round_digits must be between 0 and 15")

    xacro_args = model.get("xacro_args", [])
    if not isinstance(xacro_args, list):
        raise WorkbenchError("model.xacro_args must be a list")

    return WorkbenchConfig(
        path=path,
        raw=raw,
        package_name=package_name,
        package_dir=package_dir,
        urdf_path=urdf_path,
        expand_xacro=bool(model.get("expand_xacro", False)),
        xacro_args=tuple(str(value) for value in xacro_args),
        package_paths=package_paths,
        base=base_cfg,
        joint_positions=joint_positions,
        frames=tuple(frames),
        frames_output=frames_output,
        index_output=index_output,
        round_digits=round_digits,
    )


def _direct_child(element: ET.Element, name: str) -> ET.Element | None:
    return next((child for child in element if strip_tag(child.tag) == name), None)


def _origin(element: ET.Element | None) -> Transform:
    if element is None:
        return IDENTITY
    xyz = parse_vector(element.attrib.get("xyz"), (0.0, 0.0, 0.0))
    rpy = parse_vector(element.attrib.get("rpy"), (0.0, 0.0, 0.0))
    if xyz is None or rpy is None:
        raise WorkbenchError("URDF contains a non-numeric origin")
    return Transform(rotation=rpy_to_matrix(rpy), translation=xyz)


def _resolve_mesh(filename: str, config: WorkbenchConfig) -> Path | None:
    if filename.startswith("package://"):
        package_and_path = filename[len("package://") :]
        package, separator, remainder = package_and_path.partition("/")
        if not separator or package not in config.package_paths:
            return None
        return (config.package_paths[package] / remainder).resolve()
    if filename.startswith("file://"):
        return Path(filename[len("file://") :]).expanduser().resolve()
    path = Path(filename).expanduser()
    return path.resolve() if path.is_absolute() else (config.urdf_path.parent / path).resolve()


def _mesh_refs(link: ET.Element, section: str, config: WorkbenchConfig) -> tuple[MeshRef, ...]:
    refs: list[MeshRef] = []
    for child in link:
        if strip_tag(child.tag) != section:
            continue
        origin = _origin(_direct_child(child, "origin"))
        rpy = matrix_to_rpy(origin.rotation)
        for descendant in child.iter():
            if strip_tag(descendant.tag) != "mesh":
                continue
            filename = descendant.attrib.get("filename", "").strip()
            if filename:
                refs.append(
                    MeshRef(
                        filename=filename,
                        resolved_path=_resolve_mesh(filename, config),
                        xyz=origin.translation,
                        rpy=rpy,
                    )
                )
    return tuple(refs)


def parse_model(config: WorkbenchConfig) -> RobotModel:
    if not config.package_dir.is_dir():
        raise WorkbenchError(f"package directory not found: {config.package_dir}")
    if not config.urdf_path.is_file():
        raise WorkbenchError(f"URDF not found: {config.urdf_path}")
    xml_text = read_urdf_xml(
        config.urdf_path,
        expand_xacro=config.expand_xacro,
        xacro_args=list(config.xacro_args),
    )
    root = ET.fromstring(xml_text)
    links: dict[str, LinkModel] = {}
    joints: list[JointModel] = []

    for element in root:
        if strip_tag(element.tag) == "link":
            name = element.attrib.get("name", "").strip()
            if not name:
                raise WorkbenchError("URDF contains a link without a name")
            if name in links:
                raise WorkbenchError(f"duplicate link name: {name}")
            links[name] = LinkModel(
                name=name,
                visuals=_mesh_refs(element, "visual", config),
                collisions=_mesh_refs(element, "collision", config),
            )

    children: set[str] = set()
    joint_names: set[str] = set()
    for element in root:
        if strip_tag(element.tag) != "joint":
            continue
        name = element.attrib.get("name", "").strip()
        joint_type = element.attrib.get("type", "fixed").strip()
        parent_element = _direct_child(element, "parent")
        child_element = _direct_child(element, "child")
        if not name or parent_element is None or child_element is None:
            raise WorkbenchError("URDF contains an incomplete joint")
        if name in joint_names:
            raise WorkbenchError(f"duplicate joint name: {name}")
        joint_names.add(name)
        parent = parent_element.attrib.get("link", "").strip()
        child = child_element.attrib.get("link", "").strip()
        if parent not in links or child not in links:
            raise WorkbenchError(f"joint {name} references an unknown link")
        if child in children:
            raise WorkbenchError(f"link {child} has more than one parent joint")
        children.add(child)

        axis_element = _direct_child(element, "axis")
        axis = parse_vector(
            axis_element.attrib.get("xyz") if axis_element is not None else None,
            (1.0, 0.0, 0.0),
        )
        if axis is None:
            raise WorkbenchError(f"joint {name} has a non-numeric axis")
        limit_element = _direct_child(element, "limit")
        lower = upper = None
        if limit_element is not None:
            try:
                lower = float(limit_element.attrib["lower"]) if "lower" in limit_element.attrib else None
                upper = float(limit_element.attrib["upper"]) if "upper" in limit_element.attrib else None
            except ValueError as exc:
                raise WorkbenchError(f"joint {name} has a non-numeric limit") from exc
        joints.append(
            JointModel(
                name=name,
                joint_type=joint_type,
                parent=parent,
                child=child,
                origin=_origin(_direct_child(element, "origin")),
                axis=axis,
                lower=lower,
                upper=upper,
            )
        )

    roots = tuple(sorted(set(links) - children))
    return RobotModel(
        name=root.attrib.get("name", "robot"),
        links=links,
        joints=tuple(joints),
        roots=roots,
    )


def _normalized_axis(axis: tuple[float, float, float], joint_name: str) -> tuple[float, float, float]:
    length = math.sqrt(sum(value * value for value in axis))
    if length < 1e-12:
        raise WorkbenchError(f"joint {joint_name} has a zero-length axis")
    return tuple(value / length for value in axis)  # type: ignore[return-value]


def _axis_rotation(axis: tuple[float, float, float], angle: float) -> Transform:
    x, y, z = axis
    c = math.cos(angle)
    s = math.sin(angle)
    one_c = 1.0 - c
    rotation = (
        (c + x * x * one_c, x * y * one_c - z * s, x * z * one_c + y * s),
        (y * x * one_c + z * s, c + y * y * one_c, y * z * one_c - x * s),
        (z * x * one_c - y * s, z * y * one_c + x * s, c + z * z * one_c),
    )
    return Transform(rotation=rotation, translation=(0.0, 0.0, 0.0))


def evaluated_joint_transform(joint: JointModel, positions: dict[str, float]) -> Transform:
    value = positions.get(joint.name, 0.0)
    if joint.joint_type == "fixed":
        motion = IDENTITY
    elif joint.joint_type in {"revolute", "continuous"}:
        axis = _normalized_axis(joint.axis, joint.name)
        motion = _axis_rotation(axis, value)
    elif joint.joint_type == "prismatic":
        axis = _normalized_axis(joint.axis, joint.name)
        motion = Transform(
            rotation=IDENTITY.rotation,
            translation=tuple(value * item for item in axis),  # type: ignore[arg-type]
        )
    else:
        raise WorkbenchError(f"unsupported joint type for coordinate export: {joint.joint_type} ({joint.name})")
    return compose(joint.origin, motion)


def validate(config: WorkbenchConfig, model: RobotModel) -> list[str]:
    warnings: list[str] = []

    viewer = _mapping(config.raw.get("viewer", {}), "viewer")
    mesh_source = str(viewer.get("mesh_source", "visual"))
    if mesh_source not in {"visual", "collision"}:
        raise WorkbenchError("viewer.mesh_source must be visual or collision")
    if not isinstance(viewer.get("allow_joint_dragging", False), bool):
        raise WorkbenchError("viewer.allow_joint_dragging must be true or false")

    ui = _mapping(config.raw.get("ui", {}), "ui")
    highlight = _mapping(ui.get("highlight", {}), "ui.highlight")
    for key, default in (("selected_opacity", 1.0), ("unselected_opacity", 0.22)):
        try:
            opacity = float(highlight.get(key, default))
        except (TypeError, ValueError) as exc:
            raise WorkbenchError(f"ui.highlight.{key} must be numeric") from exc
        if not 0.0 <= opacity <= 1.0:
            raise WorkbenchError(f"ui.highlight.{key} must be between 0 and 1")
    try:
        axes_length = float(highlight.get("axes_length_m", 0.15))
    except (TypeError, ValueError) as exc:
        raise WorkbenchError("ui.highlight.axes_length_m must be numeric") from exc
    if axes_length <= 0.0:
        raise WorkbenchError("ui.highlight.axes_length_m must be greater than 0")

    base_link = str(config.base["source_link"])
    if base_link not in model.links:
        raise WorkbenchError(f"base.source_link does not exist: {base_link}")
    if len(model.roots) != 1:
        policy = _mapping(config.raw.get("validation", {}), "validation").get(
            "require_single_root", True
        )
        message = f"URDF has {len(model.roots)} root links: {', '.join(model.roots)}"
        if policy:
            raise WorkbenchError(message)
        warnings.append(message)

    joints_by_name = {joint.name: joint for joint in model.joints}
    unknown_positions = sorted(set(config.joint_positions) - set(joints_by_name))
    if unknown_positions:
        raise WorkbenchError(f"joint_positions contains unknown joints: {', '.join(unknown_positions)}")
    enforce_limits = bool(
        _mapping(config.raw.get("validation", {}), "validation").get(
            "enforce_joint_limits", True
        )
    )
    for name, value in config.joint_positions.items():
        joint = joints_by_name[name]
        if enforce_limits and joint.joint_type != "continuous":
            if joint.lower is not None and value < joint.lower:
                raise WorkbenchError(f"joint {name} value {value} is below lower limit {joint.lower}")
            if joint.upper is not None and value > joint.upper:
                raise WorkbenchError(f"joint {name} value {value} is above upper limit {joint.upper}")

    for frame in config.frames:
        if frame["source_link"] not in model.links:
            raise WorkbenchError(
                f"frame {frame['frame_name']} references unknown link {frame['source_link']}"
            )

    missing_meshes: list[str] = []
    unresolved_meshes: list[str] = []
    for link in model.links.values():
        for ref in (*link.visuals, *link.collisions):
            if ref.resolved_path is None:
                unresolved_meshes.append(f"{link.name}: {ref.filename}")
            elif not ref.resolved_path.is_file():
                missing_meshes.append(f"{link.name}: {ref.resolved_path}")
    mesh_policy = str(
        _mapping(config.raw.get("validation", {}), "validation").get(
            "missing_mesh", "error"
        )
    )
    mesh_messages = []
    if unresolved_meshes:
        mesh_messages.append(f"{len(unresolved_meshes)} unresolved mesh references")
    if missing_meshes:
        mesh_messages.append(f"{len(missing_meshes)} missing mesh files")
    if mesh_messages:
        message = "; ".join(mesh_messages)
        if mesh_policy == "error":
            details = (unresolved_meshes + missing_meshes)[:10]
            raise WorkbenchError(message + ":\n  " + "\n  ".join(details))
        warnings.append(message)
    return warnings


def _offset(value: Any, label: str) -> Transform:
    mapping = _mapping(value or {}, label)
    xyz_value = mapping.get("xyz", [0.0, 0.0, 0.0])
    rpy_value = mapping.get("rpy", [0.0, 0.0, 0.0])
    if not isinstance(xyz_value, list) or not isinstance(rpy_value, list):
        raise WorkbenchError(f"{label}.xyz and {label}.rpy must be lists")
    xyz = parse_vector(" ".join(str(item) for item in xyz_value), (0.0, 0.0, 0.0))
    rpy = parse_vector(" ".join(str(item) for item in rpy_value), (0.0, 0.0, 0.0))
    if xyz is None or rpy is None:
        raise WorkbenchError(f"{label}.xyz and {label}.rpy must contain three numbers")
    return Transform(rotation=rpy_to_matrix(rpy), translation=xyz)


def find_transform(
    model: RobotModel,
    start: str,
    target: str,
    positions: dict[str, float],
) -> tuple[Transform, list[str], list[str]]:
    graph: dict[str, list[tuple[str, JointModel, bool]]] = defaultdict(list)
    for joint in model.joints:
        graph[joint.parent].append((joint.child, joint, False))
        graph[joint.child].append((joint.parent, joint, True))
    queue: deque[tuple[str, Transform, list[str], list[str]]] = deque(
        [(start, IDENTITY, [], [])]
    )
    visited = {start}
    while queue:
        link, transform, path, movable = queue.popleft()
        if link == target:
            return transform, path, movable
        for next_link, joint, reverse in graph.get(link, []):
            if next_link in visited:
                continue
            edge = evaluated_joint_transform(joint, positions)
            if reverse:
                edge = invert(edge)
            visited.add(next_link)
            queue.append(
                (
                    next_link,
                    compose(transform, edge),
                    [*path, joint.name + ("^-1" if reverse else "")],
                    [*movable, joint.name]
                    if joint.joint_type != "fixed"
                    else movable,
                )
            )
    raise WorkbenchError(f"no joint path from {start} to {target}")


def _rounded(values: tuple[float, ...], digits: int) -> list[float]:
    return [round(value, digits) for value in values]


def _quaternion(rotation: tuple[tuple[float, float, float], ...]) -> tuple[float, float, float, float]:
    trace = rotation[0][0] + rotation[1][1] + rotation[2][2]
    if trace > 0.0:
        scale = math.sqrt(trace + 1.0) * 2.0
        w = 0.25 * scale
        x = (rotation[2][1] - rotation[1][2]) / scale
        y = (rotation[0][2] - rotation[2][0]) / scale
        z = (rotation[1][0] - rotation[0][1]) / scale
    elif rotation[0][0] > rotation[1][1] and rotation[0][0] > rotation[2][2]:
        scale = math.sqrt(1.0 + rotation[0][0] - rotation[1][1] - rotation[2][2]) * 2.0
        w = (rotation[2][1] - rotation[1][2]) / scale
        x = 0.25 * scale
        y = (rotation[0][1] + rotation[1][0]) / scale
        z = (rotation[0][2] + rotation[2][0]) / scale
    elif rotation[1][1] > rotation[2][2]:
        scale = math.sqrt(1.0 + rotation[1][1] - rotation[0][0] - rotation[2][2]) * 2.0
        w = (rotation[0][2] - rotation[2][0]) / scale
        x = (rotation[0][1] + rotation[1][0]) / scale
        y = 0.25 * scale
        z = (rotation[1][2] + rotation[2][1]) / scale
    else:
        scale = math.sqrt(1.0 + rotation[2][2] - rotation[0][0] - rotation[1][1]) * 2.0
        w = (rotation[1][0] - rotation[0][1]) / scale
        x = (rotation[0][2] + rotation[2][0]) / scale
        y = (rotation[1][2] + rotation[2][1]) / scale
        z = 0.25 * scale
    return (x, y, z, w)


def build_frames_document(config: WorkbenchConfig, model: RobotModel) -> dict[str, Any]:
    base_link = str(config.base["source_link"])
    base_offset = _offset(config.base.get("local_offset"), "base.local_offset")
    digits = config.round_digits
    frame_entries: dict[str, Any] = {}
    for frame in config.frames:
        link_transform, path, movable = find_transform(
            model, base_link, str(frame["source_link"]), config.joint_positions
        )
        target_offset = _offset(
            frame.get("local_offset"), f"frame {frame['frame_name']}.local_offset"
        )
        transform = compose(compose(invert(base_offset), link_transform), target_offset)
        frame_entries[str(frame["frame_name"])] = {
            "source_link": str(frame["source_link"]),
            "relative_to": str(config.base["frame_name"]),
            "xyz_m": _rounded(transform.translation, digits),
            "rpy_rad": _rounded(matrix_to_rpy(transform.rotation), digits),
            "quaternion_xyzw": _rounded(_quaternion(transform.rotation), digits),
            "joint_path": path,
            "depends_on_movable_joints": movable,
        }
    return {
        "schema_version": 1,
        "model": {
            "package_name": config.package_name,
            "urdf": str(config.urdf_path),
        },
        "base": {
            "frame_name": str(config.base["frame_name"]),
            "source_link": base_link,
            "local_offset": config.base.get("local_offset", {}),
        },
        "joint_positions": config.joint_positions,
        "units": {"translation": "meter", "rotation_rpy": "radian"},
        "frames": frame_entries,
    }


def _mesh_dict(ref: MeshRef) -> dict[str, Any]:
    return {
        "filename": ref.filename,
        "resolved_path": str(ref.resolved_path) if ref.resolved_path else None,
        "exists": bool(ref.resolved_path and ref.resolved_path.is_file()),
        "origin": {"xyz": list(ref.xyz), "rpy": list(ref.rpy)},
    }


def build_component_index(config: WorkbenchConfig, model: RobotModel) -> dict[str, Any]:
    parents = {joint.child: joint.name for joint in model.joints}
    children: dict[str, list[str]] = defaultdict(list)
    mesh_to_links: dict[str, set[str]] = defaultdict(set)
    links: dict[str, Any] = {}
    base_link = str(config.base["source_link"])
    for joint in model.joints:
        children[joint.parent].append(joint.name)
    for link in model.links.values():
        for ref in link.visuals:
            mesh_to_links[ref.filename].add(link.name)
        try:
            pose, path, movable = find_transform(
                model, base_link, link.name, config.joint_positions
            )
            pose_data: dict[str, Any] | None = {
                "xyz_m": _rounded(pose.translation, config.round_digits),
                "rpy_rad": _rounded(matrix_to_rpy(pose.rotation), config.round_digits),
                "joint_path": path,
                "depends_on_movable_joints": movable,
            }
        except WorkbenchError:
            pose_data = None
        links[link.name] = {
            "visuals": [_mesh_dict(ref) for ref in link.visuals],
            "collisions": [_mesh_dict(ref) for ref in link.collisions],
            "parent_joint": parents.get(link.name),
            "child_joints": sorted(children.get(link.name, [])),
            "pose_from_configured_base": pose_data,
        }
    return {
        "schema_version": 1,
        "model": {
            "name": model.name,
            "package_name": config.package_name,
            "package_dir": str(config.package_dir),
            "urdf": str(config.urdf_path),
        },
        "summary": {
            "link_count": len(model.links),
            "joint_count": len(model.joints),
            "root_links": list(model.roots),
            "unique_visual_mesh_count": len(mesh_to_links),
        },
        "configured_base_link": base_link,
        "joint_positions": config.joint_positions,
        "ui": config.raw.get("ui", {}),
        "links": links,
        "visual_mesh_to_links": {
            filename: sorted(link_names)
            for filename, link_names in sorted(mesh_to_links.items())
        },
    }


def _write_yaml(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8"
    )


def _write_json(path: Path, data: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )


def _summary(config: WorkbenchConfig, model: RobotModel, warnings: list[str]) -> str:
    visual_meshes = {
        ref.filename for link in model.links.values() for ref in link.visuals
    }
    movable = [joint for joint in model.joints if joint.joint_type != "fixed"]
    lines = [
        f"model: {model.name}",
        f"urdf: {config.urdf_path}",
        f"links: {len(model.links)}",
        f"joints: {len(model.joints)} ({len(movable)} movable)",
        f"visual meshes: {len(visual_meshes)} unique",
        f"base: {config.base['frame_name']} <- {config.base['source_link']}",
        f"semantic frames: {len(config.frames)}",
    ]
    lines.extend(f"warning: {warning}" for warning in warnings)
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Build a selectable component index and semantic-frame YAML from a URDF."
    )
    parser.add_argument("config", type=Path, help="Workbench YAML configuration.")
    parser.add_argument(
        "--check", action="store_true", help="Validate and print a summary without writing outputs."
    )
    parser.add_argument(
        "--list", metavar="TEXT", help="List links whose link or visual-mesh name contains TEXT."
    )
    parser.add_argument("--frames-output", type=Path, help="Override output.frames_yaml.")
    parser.add_argument("--index-output", type=Path, help="Override output.component_index_json.")
    args = parser.parse_args(argv)

    try:
        config = load_config(args.config)
        model = parse_model(config)
        warnings = validate(config, model)
        print(_summary(config, model, warnings))

        if args.list is not None:
            query = args.list.casefold()
            matches = []
            for link in model.links.values():
                visual_names = [ref.filename for ref in link.visuals]
                haystack = " ".join([link.name, *visual_names]).casefold()
                if query in haystack:
                    matches.append((link.name, visual_names))
            for link_name, meshes in matches:
                print(f"{link_name}\t{', '.join(meshes) if meshes else '-'}")
            print(f"matches: {len(matches)}")
            return 0

        if args.check:
            return 0

        frames_output = args.frames_output.resolve() if args.frames_output else config.frames_output
        index_output = args.index_output.resolve() if args.index_output else config.index_output
        _write_yaml(frames_output, build_frames_document(config, model))
        _write_json(index_output, build_component_index(config, model))
        print(f"frames yaml: {frames_output}")
        print(f"component index: {index_output}")
        return 0
    except (OSError, ET.ParseError, WorkbenchError, yaml.YAMLError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
