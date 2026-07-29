# URDF/Xacro TF Audit

- Source: `/home/liantian/vision_utils/models/exported/r2/rough_model/r2_rough_sensor_frames.urdf.xacro`
- Base frame: `base_link`
- Links: 5
- Joints: 4 (4 fixed, 0 non-fixed)

## Sensor-like Frames

| Frame | Fixed path | xyz from base (m) | rpy from base (rad) | Joint path |
| --- | --- | --- | --- | --- |
| `camera_link` | yes | `0.3 0 0.35` | `0 -0 0` | `base_to_camera_joint` |
| `camera_optical_frame` | yes | `0.3 0 0.35` | `-1.5708 -0 -1.5708` | `base_to_camera_joint -> camera_to_optical_joint` |
| `lidar_frame` | yes | `0.2 0 0.45` | `0 -0 0` | `base_to_lidar_joint -> lidar_to_measurement_joint` |
| `lidar_link` | yes | `0.2 0 0.45` | `0 -0 0` | `base_to_lidar_joint` |
