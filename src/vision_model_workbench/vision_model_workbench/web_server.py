from __future__ import annotations

import argparse
import copy
import json
import mimetypes
import os
import sys
import tempfile
import threading
import urllib.parse
import webbrowser
import xml.etree.ElementTree as ET
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import yaml

from .workbench import (
    WorkbenchConfig,
    WorkbenchError,
    _write_json,
    _write_yaml,
    build_component_index,
    build_frames_document,
    load_config,
    parse_model,
    validate,
)


class WorkbenchState:
    def __init__(self, config_path: Path):
        self.config_path = config_path.expanduser().resolve()
        self.lock = threading.RLock()
        self.reload(write_outputs=True)

    def reload(self, write_outputs: bool) -> None:
        with self.lock:
            config = load_config(self.config_path)
            model = parse_model(config)
            warnings = validate(config, model)
            frames_document = build_frames_document(config, model)
            component_index = build_component_index(config, model)
            if write_outputs:
                _write_yaml(config.frames_output, frames_document)
                _write_json(config.index_output, component_index)
            self.config = config
            self.model = model
            self.warnings = warnings
            self.frames_document = frames_document
            self.component_index = component_index

    def editable_config(self) -> dict[str, Any]:
        with self.lock:
            return {
                "schema_version": 1,
                "config_path": str(self.config.path),
                "model": {
                    "package_name": self.config.package_name,
                    "package_dir": str(self.config.package_dir),
                    "urdf": str(self.config.urdf_path),
                },
                "base": copy.deepcopy(self.config.base),
                "joint_positions": copy.deepcopy(self.config.joint_positions),
                "frames": copy.deepcopy(list(self.config.frames)),
                "ui": copy.deepcopy(self.config.raw.get("ui", {})),
                "viewer": copy.deepcopy(self.config.raw.get("viewer", {})),
                "warnings": list(self.warnings),
                "outputs": {
                    "frames_yaml": str(self.config.frames_output),
                    "component_index_json": str(self.config.index_output),
                },
            }

    def save_annotations(self, payload: Any) -> dict[str, Any]:
        if not isinstance(payload, dict):
            raise WorkbenchError("request body must be a JSON object")
        base = payload.get("base")
        frames = payload.get("frames")
        joint_positions = payload.get("joint_positions")
        viewer = payload.get("viewer")
        if not isinstance(base, dict) or not isinstance(frames, list):
            raise WorkbenchError("base must be an object and frames must be a list")
        if joint_positions is not None and not isinstance(joint_positions, dict):
            raise WorkbenchError("joint_positions must be an object")
        if viewer is not None and not isinstance(viewer, dict):
            raise WorkbenchError("viewer must be an object")

        with self.lock:
            updated = copy.deepcopy(self.config.raw)
            updated["base"] = base
            updated["frames"] = frames
            if joint_positions is not None:
                updated["joint_positions"] = joint_positions
            if viewer is not None:
                updated["viewer"] = viewer

            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            temporary_name: str | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    "w",
                    suffix=".yaml",
                    prefix=".workbench-",
                    dir=self.config_path.parent,
                    delete=False,
                    encoding="utf-8",
                ) as temporary:
                    temporary_name = temporary.name
                    yaml.safe_dump(
                        updated,
                        temporary,
                        allow_unicode=True,
                        sort_keys=False,
                    )
                candidate_path = Path(temporary_name)
                candidate_config = load_config(candidate_path)
                candidate_model = parse_model(candidate_config)
                validate(candidate_config, candidate_model)
                os.replace(candidate_path, self.config_path)
                temporary_name = None
                self.reload(write_outputs=True)
            finally:
                if temporary_name:
                    Path(temporary_name).unlink(missing_ok=True)
        return {
            "ok": True,
            "config": str(self.config_path),
            "frames_yaml": str(self.config.frames_output),
            "component_index_json": str(self.config.index_output),
            "frame_count": len(self.config.frames),
        }

    def viewer_urdf(self, mesh_source_override: str | None = None) -> bytes:
        with self.lock:
            root = ET.fromstring(self.config.urdf_path.read_text(encoding="utf-8"))
            viewer_config = self.config.raw.get("viewer", {})
            configured_mesh_source = (
                viewer_config.get("mesh_source", "visual")
                if isinstance(viewer_config, dict)
                else "visual"
            )
            mesh_source = mesh_source_override or configured_mesh_source
            if mesh_source not in {"visual", "collision"}:
                raise WorkbenchError("viewer.mesh_source must be visual or collision")
            # Selection/highlighting only needs visual geometry.  Removing
            # collision + inertial blocks avoids loading hundreds of duplicate
            # STL files while the full original URDF remains the source for all
            # transform and validation calculations.
            for link in [element for element in root if element.tag.rsplit("}", 1)[-1] == "link"]:
                if mesh_source == "collision":
                    visuals = [
                        child for child in link
                        if child.tag.rsplit("}", 1)[-1] == "visual"
                    ]
                    collisions = [
                        child for child in link
                        if child.tag.rsplit("}", 1)[-1] == "collision"
                    ]
                    for visual, collision in zip(visuals, collisions):
                        visual_geometry = next(
                            (
                                child for child in visual
                                if child.tag.rsplit("}", 1)[-1] == "geometry"
                            ),
                            None,
                        )
                        collision_geometry = next(
                            (
                                child for child in collision
                                if child.tag.rsplit("}", 1)[-1] == "geometry"
                            ),
                            None,
                        )
                        if visual_geometry is not None and collision_geometry is not None:
                            visual.remove(visual_geometry)
                            visual.append(copy.deepcopy(collision_geometry))
                for child in list(link):
                    if child.tag.rsplit("}", 1)[-1] in {"collision", "inertial"}:
                        link.remove(child)

            package_prefix = f"package://{self.config.package_name}/"
            for mesh in root.iter():
                if mesh.tag.rsplit("}", 1)[-1] != "mesh":
                    continue
                filename = mesh.attrib.get("filename", "")
                if filename.startswith(package_prefix):
                    # URDFLoader prefixes this relative path with the URL base
                    # of /model.urdf, producing the local /pkg/... route.
                    mesh.attrib["filename"] = "pkg/" + filename[len(package_prefix) :]
            return ET.tostring(root, encoding="utf-8", xml_declaration=True)

    def package_file(self, relative_url: str) -> Path:
        relative = urllib.parse.unquote(relative_url).lstrip("/")
        candidate = (self.config.package_dir / relative).resolve()
        root = self.config.package_dir.resolve()
        try:
            candidate.relative_to(root)
        except ValueError as exc:
            raise WorkbenchError("requested file is outside the model package") from exc
        if not candidate.is_file():
            raise FileNotFoundError(candidate)
        return candidate


def _content_type(path: Path) -> str:
    overrides = {
        ".dae": "model/vnd.collada+xml",
        ".stl": "model/stl",
        ".urdf": "application/xml",
        ".xacro": "application/xml",
    }
    return overrides.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"


def make_handler(state: WorkbenchState) -> type[BaseHTTPRequestHandler]:
    html_path = Path(__file__).with_name("web") / "index.html"

    class Handler(BaseHTTPRequestHandler):
        server_version = "vision-model-workbench/0.1"

        def log_message(self, fmt: str, *args: object) -> None:
            if self.path.startswith("/pkg/"):
                return
            print(f"[vmb-web] {self.address_string()} {fmt % args}")

        def _send(self, body: bytes, content_type: str, status: int = 200) -> None:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-cache")
            self.end_headers()
            try:
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                # Browsers routinely cancel outstanding large-mesh requests on
                # refresh/close.  The request is already gone; no error response
                # can be delivered and no server traceback is useful.
                pass

        def _json(self, value: Any, status: int = 200) -> None:
            body = (json.dumps(value, ensure_ascii=False) + "\n").encode("utf-8")
            self._send(body, "application/json; charset=utf-8", status)

        def _error(self, status: int, message: str) -> None:
            self._json({"error": message}, status)

        def do_GET(self) -> None:  # noqa: N802
            url = urllib.parse.urlsplit(self.path)
            path = url.path
            try:
                if path == "/":
                    self._send(html_path.read_bytes(), "text/html; charset=utf-8")
                elif path == "/api/config":
                    self._json(state.editable_config())
                elif path == "/api/index":
                    self._json(state.component_index)
                elif path == "/api/frames":
                    self._json(state.frames_document)
                elif path == "/model.urdf":
                    query = urllib.parse.parse_qs(url.query)
                    mesh_source = query.get("mesh_source", [None])[0]
                    self._send(
                        state.viewer_urdf(mesh_source),
                        "application/xml; charset=utf-8",
                    )
                elif path.startswith("/pkg/"):
                    file_path = state.package_file(path[len("/pkg/") :])
                    self._send(file_path.read_bytes(), _content_type(file_path))
                else:
                    self._error(HTTPStatus.NOT_FOUND, "not found")
            except FileNotFoundError as exc:
                self._error(HTTPStatus.NOT_FOUND, str(exc))
            except (OSError, WorkbenchError) as exc:
                self._error(HTTPStatus.BAD_REQUEST, str(exc))

        def do_POST(self) -> None:  # noqa: N802
            path = urllib.parse.urlsplit(self.path).path
            if path != "/api/save":
                self._error(HTTPStatus.NOT_FOUND, "not found")
                return
            try:
                length = int(self.headers.get("Content-Length", "0"))
                if length > 2_000_000:
                    raise WorkbenchError("request body is too large")
                payload = json.loads(self.rfile.read(length).decode("utf-8"))
                self._json(state.save_annotations(payload))
            except (json.JSONDecodeError, OSError, WorkbenchError, yaml.YAMLError) as exc:
                self._error(HTTPStatus.BAD_REQUEST, str(exc))

    return Handler


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Serve the interactive robot component/frame annotation UI."
    )
    parser.add_argument("config", type=Path, help="Workbench YAML configuration.")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        print("error: port must be between 1 and 65535", file=sys.stderr)
        return 2
    try:
        state = WorkbenchState(args.config)
        server = ThreadingHTTPServer((args.host, args.port), make_handler(state))
    except (OSError, WorkbenchError, yaml.YAMLError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2

    url = f"http://{args.host}:{server.server_port}/"
    print(f"vision model workbench: {url}")
    print(f"config: {state.config_path}")
    if not args.no_browser:
        threading.Timer(0.4, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
