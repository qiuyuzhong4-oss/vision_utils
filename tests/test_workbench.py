import math
import tempfile
import unittest
from pathlib import Path

import yaml

from vision_model_workbench.workbench import (
    WorkbenchError,
    build_component_index,
    build_frames_document,
    load_config,
    parse_model,
    validate,
)
from vision_model_workbench.web_server import WorkbenchState


URDF = """\
<robot name="fixture">
  <link name="base_link">
    <visual><geometry><mesh filename="package://fixture/meshes/shared.dae"/></geometry></visual>
    <collision><geometry><mesh filename="package://fixture/meshes/shared.stl"/></geometry></collision>
  </link>
  <link name="fixed_part">
    <visual><geometry><mesh filename="package://fixture/meshes/shared.dae"/></geometry></visual>
  </link>
  <link name="moving_part"/>
  <joint name="fixed_joint" type="fixed">
    <origin xyz="1 0 0" rpy="0 0 0"/>
    <parent link="base_link"/><child link="fixed_part"/>
  </joint>
  <joint name="turn_joint" type="revolute">
    <origin xyz="0 1 0" rpy="0 0 0"/>
    <parent link="base_link"/><child link="moving_part"/>
    <axis xyz="0 0 1"/><limit lower="-3.2" upper="3.2" effort="1" velocity="1"/>
  </joint>
</robot>
"""


class WorkbenchTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        package = self.root / "fixture"
        (package / "urdf").mkdir(parents=True)
        (package / "meshes").mkdir()
        (package / "urdf" / "robot.urdf").write_text(URDF, encoding="utf-8")
        (package / "meshes" / "shared.dae").write_text("mesh", encoding="utf-8")
        (package / "meshes" / "shared.stl").write_text("mesh", encoding="utf-8")
        config = {
            "schema_version": 1,
            "model": {
                "package_name": "fixture",
                "package_dir": str(package),
                "urdf": "urdf/robot.urdf",
            },
            "base": {
                "source_link": "base_link",
                "frame_name": "base_link",
                "local_offset": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]},
            },
            "joint_positions": {"turn_joint": math.pi / 2},
            "frames": [
                {
                    "frame_name": "sensor_frame",
                    "source_link": "moving_part",
                    "local_offset": {"xyz": [1, 0, 0], "rpy": [0, 0, 0]},
                }
            ],
            "validation": {"missing_mesh": "error"},
            "viewer": {"mesh_source": "collision"},
            "output": {
                "frames_yaml": "frames.yaml",
                "component_index_json": "index.json",
                "round_digits": 6,
            },
        }
        self.config_path = self.root / "workbench.yaml"
        self.config_path.write_text(
            yaml.safe_dump(config, sort_keys=False), encoding="utf-8"
        )

    def tearDown(self):
        self.temp.cleanup()

    def test_joint_position_and_local_offset_are_applied(self):
        config = load_config(self.config_path)
        model = parse_model(config)
        self.assertEqual(validate(config, model), [])
        frame = build_frames_document(config, model)["frames"]["sensor_frame"]
        self.assertEqual(frame["xyz_m"], [0.0, 2.0, 0.0])
        self.assertAlmostEqual(frame["rpy_rad"][2], math.pi / 2, places=6)
        self.assertEqual(frame["depends_on_movable_joints"], ["turn_joint"])

    def test_mesh_file_maps_to_all_link_instances(self):
        config = load_config(self.config_path)
        model = parse_model(config)
        index = build_component_index(config, model)
        links = index["visual_mesh_to_links"]["package://fixture/meshes/shared.dae"]
        self.assertEqual(links, ["base_link", "fixed_part"])

    def test_viewer_and_highlight_parameters_are_validated(self):
        config = load_config(self.config_path)
        model = parse_model(config)
        config.raw["viewer"]["mesh_source"] = "unsupported"
        with self.assertRaisesRegex(WorkbenchError, "viewer.mesh_source"):
            validate(config, model)

        config.raw["viewer"]["mesh_source"] = "visual"
        config.raw["ui"] = {"highlight": {"selected_opacity": 1.2}}
        with self.assertRaisesRegex(WorkbenchError, "selected_opacity"):
            validate(config, model)

    def test_web_state_rewrites_mesh_urls_and_saves_annotations(self):
        state = WorkbenchState(self.config_path)
        viewer_urdf = state.viewer_urdf()
        self.assertIn(b'filename="pkg/meshes/shared.stl"', viewer_urdf)
        visual_urdf = state.viewer_urdf("visual")
        self.assertIn(b'filename="pkg/meshes/shared.dae"', visual_urdf)
        self.assertNotIn(b"<inertial", viewer_urdf)
        self.assertNotIn(b"<collision", viewer_urdf)
        result = state.save_annotations(
            {
                "base": {
                    "source_link": "base_link",
                    "frame_name": "robot_base",
                    "local_offset": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]},
                },
                "joint_positions": {"turn_joint": 0.0},
                "viewer": {
                    "mesh_source": "visual",
                    "allow_joint_dragging": False,
                },
                "frames": [
                    {
                        "frame_name": "fixed_frame",
                        "source_link": "fixed_part",
                        "enabled": True,
                        "local_offset": {"xyz": [0, 0, 0], "rpy": [0, 0, 0]},
                    }
                ],
            }
        )
        self.assertTrue(result["ok"])
        saved = yaml.safe_load(self.config_path.read_text(encoding="utf-8"))
        self.assertEqual(saved["base"]["frame_name"], "robot_base")
        self.assertEqual(saved["frames"][0]["frame_name"], "fixed_frame")
        self.assertEqual(saved["viewer"]["mesh_source"], "visual")
        self.assertFalse(saved["viewer"]["allow_joint_dragging"])


if __name__ == "__main__":
    unittest.main()
