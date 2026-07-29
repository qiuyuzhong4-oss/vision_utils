# R2 Rough Sensor Frame Model

这个目录是为了**绕过当前 Ubuntu 不能直接读取 SolidWorks 原生文件的问题**。

`r2_rough_sensor_frames.urdf.xacro` 不是机械 CAD 导出物，而是视觉侧临时可用的 TF 骨架：

- `base_link`
- `camera_link`
- `camera_optical_frame`
- `lidar_link`
- `lidar_frame`

用途：

1. 先用尺子量一个粗略 `base_link -> camera_link` 和 `base_link -> lidar_link`。
2. 把值填到 xacro args 或直接改 origin。
3. 用 RViz / tf2 / 标定程序跑完整流程。
4. 机械侧真正导出 SolidWorks URDF 后，再替换这个临时模型。

示例审计：

```bash
/home/liantian/vision_utils/bin/vmb-audit-urdf \
  /home/liantian/vision_utils/models/exported/r2/rough_model/r2_rough_sensor_frames.urdf.xacro \
  --expand-xacro \
  --base base_link \
  --targets camera_link camera_optical_frame lidar_link lidar_frame
```

