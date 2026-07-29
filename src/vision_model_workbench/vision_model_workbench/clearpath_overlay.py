from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any


CATALOG: dict[str, dict[str, Any]] = {
    "realsense_d435i": {
        "macro": "intel_realsense",
        "include": "$(find clearpath_sensors_description)/urdf/intel_realsense.urdf.xacro",
        "defaults": {"model": "d435i"},
    },
    "realsense_d455": {
        "macro": "intel_realsense",
        "include": "$(find clearpath_sensors_description)/urdf/intel_realsense.urdf.xacro",
        "defaults": {"model": "d455"},
    },
    "oakd_pro": {
        "macro": "luxonis_oakd",
        "include": "$(find clearpath_sensors_description)/urdf/luxonis_oakd.urdf.xacro",
        "defaults": {"model": "pro"},
    },
    "hokuyo_ust": {
        "macro": "hokuyo_ust",
        "include": "$(find clearpath_sensors_description)/urdf/hokuyo_ust.urdf.xacro",
        "defaults": {},
    },
    "sick_lms1xx": {
        "macro": "sick_lms1xx",
        "include": "$(find clearpath_sensors_description)/urdf/sick_lms1xx.urdf.xacro",
        "defaults": {},
    },
    "velodyne_vlp16": {
        "macro": "velodyne_lidar",
        "include": "$(find clearpath_sensors_description)/urdf/velodyne_lidar.urdf.xacro",
        "defaults": {},
    },
}


def load_manifest(path: Path) -> dict[str, Any]:
    text = path.read_text(encoding="utf-8")
    if path.suffix.lower() == ".json":
        return json.loads(text)

    try:
        import yaml
    except ImportError as exc:
        raise RuntimeError("PyYAML is required for YAML manifests. Use JSON or install python3-yaml.") from exc

    data = yaml.safe_load(text)
    if not isinstance(data, dict):
        raise ValueError("manifest root must be a mapping")
    return data


def vector_to_attr(value: Any, field_name: str) -> str:
    if not isinstance(value, list | tuple) or len(value) != 3:
        raise ValueError(f"{field_name} must be a 3-element list")
    return " ".join(str(float(item)) for item in value)


def xml_escape(value: Any) -> str:
    return (
        str(value)
        .replace("&", "&amp;")
        .replace('"', "&quot;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


def render_overlay(manifest: dict[str, Any]) -> str:
    robot_name = manifest.get("robot_name", "sensor_overlay")
    sensors = manifest.get("sensors", [])
    if not isinstance(sensors, list):
        raise ValueError("sensors must be a list")

    includes: list[str] = []
    calls: list[str] = []

    for sensor in sensors:
        if not isinstance(sensor, dict):
            raise ValueError("each sensor entry must be a mapping")

        kind = sensor.get("kind")
        if kind not in CATALOG:
            available = ", ".join(sorted(CATALOG))
            raise ValueError(f"unknown sensor kind {kind!r}. Available: {available}")

        spec = CATALOG[kind]
        include = sensor.get("include", spec["include"])
        if include not in includes:
            includes.append(include)

        attrs = {
            "name": sensor["name"],
            "parent_link": sensor["parent_link"],
            **spec.get("defaults", {}),
            **sensor.get("args", {}),
        }
        attr_text = " ".join(f'{key}="{xml_escape(value)}"' for key, value in attrs.items())
        xyz = vector_to_attr(sensor.get("xyz", [0, 0, 0]), "xyz")
        rpy = vector_to_attr(sensor.get("rpy", [0, 0, 0]), "rpy")
        calls.append(
            f'  <xacro:{spec["macro"]} {attr_text}>\n'
            f'    <origin xyz="{xyz}" rpy="{rpy}"/>\n'
            f'  </xacro:{spec["macro"]}>'
        )

    lines = [
        '<?xml version="1.0"?>',
        f'<robot xmlns:xacro="http://www.ros.org/wiki/xacro" name="{xml_escape(robot_name)}">',
    ]

    if manifest.get("namespace_arg", True):
        lines.append('  <xacro:arg name="namespace" default=""/>')

    for include in includes:
        lines.append(f'  <xacro:include filename="{xml_escape(include)}"/>')

    if calls:
        lines.append("")
        lines.extend(calls)

    lines.append("</robot>")
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate a Clearpath sensor overlay xacro from a manifest.")
    parser.add_argument("manifest", type=Path, help="YAML/JSON sensor manifest.")
    parser.add_argument("--output", type=Path, default=Path("generated/sensors_overlay.xacro"))
    args = parser.parse_args(argv)

    overlay = render_overlay(load_manifest(args.manifest))
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(overlay, encoding="utf-8")
    print(f"Wrote {args.output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

