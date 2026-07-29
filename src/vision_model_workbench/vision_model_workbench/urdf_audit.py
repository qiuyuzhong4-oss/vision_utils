from __future__ import annotations

import argparse
import ast
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections import defaultdict, deque
from dataclasses import dataclass
from pathlib import Path
from typing import Iterable


SENSOR_KEYWORDS = (
    "camera",
    "rgb",
    "depth",
    "optical",
    "scan",
    "laser",
    "lidar",
    "velodyne",
    "ouster",
    "hokuyo",
    "sick",
    "realsense",
    "oakd",
    "zed",
)


@dataclass(frozen=True)
class Transform:
    rotation: tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]
    translation: tuple[float, float, float]


@dataclass(frozen=True)
class Joint:
    name: str
    joint_type: str
    parent: str
    child: str
    xyz: tuple[float, float, float] | None
    rpy: tuple[float, float, float] | None


IDENTITY = Transform(
    rotation=((1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)),
    translation=(0.0, 0.0, 0.0),
)


def normalize_frame(name: str) -> str:
    """Remove common xacro namespace placeholders from a frame name."""
    replacements = (
        "${namespace}",
        "$(arg namespace)",
        "$(var namespace)",
        "${prefix}",
        "$(arg prefix)",
        "$(var prefix)",
    )
    normalized = name
    for token in replacements:
        normalized = normalized.replace(token, "")
    return normalized


def strip_tag(tag: str) -> str:
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def parse_vector(value: str | None, default: tuple[float, float, float]) -> tuple[float, float, float] | None:
    if value is None:
        return default
    parts = value.split()
    if len(parts) != 3:
        return None
    try:
        return (parse_number(parts[0]), parse_number(parts[1]), parse_number(parts[2]))
    except ValueError:
        return None


def parse_number(value: str) -> float:
    value = value.strip()
    if value.startswith("${") and value.endswith("}"):
        return float(eval_numeric_expr(value[2:-1]))
    return float(value)


def eval_numeric_expr(expression: str) -> float:
    """Evaluate the small numeric subset commonly left by xacro, e.g. -pi/2."""
    node = ast.parse(expression, mode="eval")
    return float(eval_numeric_node(node.body))


def eval_numeric_node(node: ast.AST) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        return float(node.value)
    if isinstance(node, ast.Name) and node.id == "pi":
        return math.pi
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub):
        return -eval_numeric_node(node.operand)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.UAdd):
        return eval_numeric_node(node.operand)
    if isinstance(node, ast.BinOp):
        left = eval_numeric_node(node.left)
        right = eval_numeric_node(node.right)
        if isinstance(node.op, ast.Add):
            return left + right
        if isinstance(node.op, ast.Sub):
            return left - right
        if isinstance(node.op, ast.Mult):
            return left * right
        if isinstance(node.op, ast.Div):
            return left / right
    raise ValueError(f"unsupported numeric expression: {ast.dump(node)}")


def rpy_to_matrix(rpy: tuple[float, float, float]) -> tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]:
    roll, pitch, yaw = rpy
    cr, sr = math.cos(roll), math.sin(roll)
    cp, sp = math.cos(pitch), math.sin(pitch)
    cy, sy = math.cos(yaw), math.sin(yaw)

    return (
        (cy * cp, cy * sp * sr - sy * cr, cy * sp * cr + sy * sr),
        (sy * cp, sy * sp * sr + cy * cr, sy * sp * cr - cy * sr),
        (-sp, cp * sr, cp * cr),
    )


def matrix_to_rpy(rotation: tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]) -> tuple[float, float, float]:
    pitch = math.atan2(-rotation[2][0], math.sqrt(rotation[0][0] ** 2 + rotation[1][0] ** 2))
    if abs(math.cos(pitch)) < 1e-9:
        roll = 0.0
        yaw = math.atan2(-rotation[0][1], rotation[1][1])
    else:
        roll = math.atan2(rotation[2][1], rotation[2][2])
        yaw = math.atan2(rotation[1][0], rotation[0][0])
    return (roll, pitch, yaw)


def matmul(a: tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]], b: tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]) -> tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]]:
    return tuple(
        tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3))
        for i in range(3)
    )  # type: ignore[return-value]


def matvec(rotation: tuple[tuple[float, float, float], tuple[float, float, float], tuple[float, float, float]], vector: tuple[float, float, float]) -> tuple[float, float, float]:
    return tuple(sum(rotation[i][k] * vector[k] for k in range(3)) for i in range(3))  # type: ignore[return-value]


def compose(a: Transform, b: Transform) -> Transform:
    rotated = matvec(a.rotation, b.translation)
    return Transform(
        rotation=matmul(a.rotation, b.rotation),
        translation=(
            a.translation[0] + rotated[0],
            a.translation[1] + rotated[1],
            a.translation[2] + rotated[2],
        ),
    )


def invert(transform: Transform) -> Transform:
    r_t = tuple(tuple(transform.rotation[j][i] for j in range(3)) for i in range(3))
    inv_t = matvec(r_t, tuple(-x for x in transform.translation))  # type: ignore[arg-type]
    return Transform(rotation=r_t, translation=inv_t)  # type: ignore[arg-type]


def joint_transform(joint: Joint) -> Transform | None:
    if joint.xyz is None or joint.rpy is None:
        return None
    return Transform(rotation=rpy_to_matrix(joint.rpy), translation=joint.xyz)


def read_urdf_xml(path: Path, expand_xacro: bool, xacro_args: list[str]) -> str:
    if not expand_xacro:
        return path.read_text(encoding="utf-8")

    xacro = shutil.which("xacro") or "/opt/ros/humble/bin/xacro"
    if not Path(xacro).exists() and shutil.which("xacro") is None:
        raise RuntimeError("xacro executable not found. Source ROS2 or install xacro.")

    cmd = [xacro, str(path), *xacro_args]
    completed = subprocess.run(cmd, check=True, text=True, capture_output=True)
    return completed.stdout


def parse_robot(xml_text: str, normalize_names: bool) -> tuple[set[str], list[Joint], list[str]]:
    warnings: list[str] = []
    with tempfile.NamedTemporaryFile("w+", suffix=".urdf", encoding="utf-8") as tmp:
        tmp.write(xml_text)
        tmp.flush()
        tree = ET.parse(tmp.name)

    root = tree.getroot()
    links: set[str] = set()
    joints: list[Joint] = []

    def maybe_normalize(value: str) -> str:
        return normalize_frame(value) if normalize_names else value

    for element in root.iter():
        if strip_tag(element.tag) == "link":
            name = element.attrib.get("name")
            if name:
                links.add(maybe_normalize(name))

    for element in root.iter():
        if strip_tag(element.tag) != "joint":
            continue

        name = maybe_normalize(element.attrib.get("name", "unnamed_joint"))
        joint_type = element.attrib.get("type", "fixed")
        parent = None
        child = None
        xyz = (0.0, 0.0, 0.0)
        rpy = (0.0, 0.0, 0.0)

        for child_element in list(element):
            tag = strip_tag(child_element.tag)
            if tag == "parent":
                parent = child_element.attrib.get("link")
            elif tag == "child":
                child = child_element.attrib.get("link")
            elif tag == "origin":
                xyz = parse_vector(child_element.attrib.get("xyz"), (0.0, 0.0, 0.0))
                rpy = parse_vector(child_element.attrib.get("rpy"), (0.0, 0.0, 0.0))

        if not parent or not child:
            warnings.append(f"joint {name} is missing parent or child")
            continue

        parent = maybe_normalize(parent)
        child = maybe_normalize(child)
        if xyz is None or rpy is None:
            warnings.append(f"joint {name} has non-numeric origin and cannot be used for transform math")

        joints.append(Joint(name=name, joint_type=joint_type, parent=parent, child=child, xyz=xyz, rpy=rpy))

    return links, joints, warnings


def is_sensor_like(name: str) -> bool:
    lowered = name.lower()
    return any(keyword in lowered for keyword in SENSOR_KEYWORDS)


def find_fixed_path(base: str, target: str, joints: Iterable[Joint]) -> tuple[Transform, list[str]] | None:
    graph: dict[str, list[tuple[str, str, Transform]]] = defaultdict(list)
    for joint in joints:
        if joint.joint_type != "fixed":
            continue
        transform = joint_transform(joint)
        if transform is None:
            continue
        graph[joint.parent].append((joint.child, joint.name, transform))
        graph[joint.child].append((joint.parent, f"{joint.name}^-1", invert(transform)))

    queue: deque[tuple[str, Transform, list[str]]] = deque([(base, IDENTITY, [])])
    visited = {base}
    while queue:
        frame, transform, path = queue.popleft()
        if frame == target:
            return transform, path
        for next_frame, joint_name, edge_transform in graph.get(frame, []):
            if next_frame in visited:
                continue
            visited.add(next_frame)
            queue.append((next_frame, compose(transform, edge_transform), [*path, joint_name]))
    return None


def round_tuple(values: tuple[float, float, float]) -> list[float]:
    return [round(value, 6) for value in values]


def audit(path: Path, base: str, targets: list[str], expand_xacro: bool, xacro_args: list[str], normalize_names: bool) -> dict:
    xml_text = read_urdf_xml(path, expand_xacro, xacro_args)
    links, joints, warnings = parse_robot(xml_text, normalize_names)
    base_frame = normalize_frame(base) if normalize_names else base
    requested_targets = [normalize_frame(target) if normalize_names else target for target in targets]

    sensor_candidates = sorted(
        link for link in links
        if is_sensor_like(link)
    )
    if requested_targets:
        sensor_candidates = sorted(set(sensor_candidates).union(requested_targets))

    frames = []
    for frame in sensor_candidates:
        result = find_fixed_path(base_frame, frame, joints)
        if result is None:
            frames.append(
                {
                    "frame": frame,
                    "reachable_by_fixed_joints": False,
                    "xyz": None,
                    "rpy": None,
                    "path": [],
                }
            )
            continue
        transform, path_names = result
        frames.append(
            {
                "frame": frame,
                "reachable_by_fixed_joints": True,
                "xyz": round_tuple(transform.translation),
                "rpy": round_tuple(matrix_to_rpy(transform.rotation)),
                "path": path_names,
            }
        )

    return {
        "source": str(path),
        "base_frame": base_frame,
        "link_count": len(links),
        "joint_count": len(joints),
        "fixed_joint_count": sum(1 for joint in joints if joint.joint_type == "fixed"),
        "nonfixed_joint_count": sum(1 for joint in joints if joint.joint_type != "fixed"),
        "frames": frames,
        "warnings": warnings,
    }


def format_markdown(report: dict) -> str:
    lines = [
        "# URDF/Xacro TF Audit",
        "",
        f"- Source: `{report['source']}`",
        f"- Base frame: `{report['base_frame']}`",
        f"- Links: {report['link_count']}",
        f"- Joints: {report['joint_count']} ({report['fixed_joint_count']} fixed, {report['nonfixed_joint_count']} non-fixed)",
        "",
        "## Sensor-like Frames",
        "",
        "| Frame | Fixed path | xyz from base (m) | rpy from base (rad) | Joint path |",
        "| --- | --- | --- | --- | --- |",
    ]
    for frame in report["frames"]:
        fixed = "yes" if frame["reachable_by_fixed_joints"] else "no"
        xyz = "-" if frame["xyz"] is None else " ".join(f"{value:.6g}" for value in frame["xyz"])
        rpy = "-" if frame["rpy"] is None else " ".join(f"{value:.6g}" for value in frame["rpy"])
        path = " -> ".join(frame["path"]) if frame["path"] else "-"
        lines.append(f"| `{frame['frame']}` | {fixed} | `{xyz}` | `{rpy}` | `{path}` |")

    if report["warnings"]:
        lines.extend(["", "## Warnings", ""])
        lines.extend(f"- {warning}" for warning in report["warnings"])

    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Audit fixed TF paths in a URDF/Xacro robot description.")
    parser.add_argument("model", type=Path, help="Path to URDF or Xacro file.")
    parser.add_argument("--base", default="base_link", help="Base frame to measure from.")
    parser.add_argument("--targets", nargs="*", default=[], help="Specific frames to include in the report.")
    parser.add_argument("--expand-xacro", action="store_true", help="Run xacro before parsing.")
    parser.add_argument("--xacro-arg", action="append", default=[], help="Extra xacro argument, e.g. name:=value.")
    parser.add_argument("--no-normalize", action="store_true", help="Do not strip common xacro namespace placeholders.")
    parser.add_argument("--format", choices=("markdown", "json"), default="markdown")
    parser.add_argument("--output", type=Path, help="Write report to file instead of stdout.")
    args = parser.parse_args(argv)

    report = audit(
        path=args.model,
        base=args.base,
        targets=args.targets,
        expand_xacro=args.expand_xacro,
        xacro_args=args.xacro_arg,
        normalize_names=not args.no_normalize,
    )

    text = json.dumps(report, ensure_ascii=False, indent=2) if args.format == "json" else format_markdown(report)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(text + "\n", encoding="utf-8")
    else:
        print(text)
    return 0


if __name__ == "__main__":
    sys.exit(main())
