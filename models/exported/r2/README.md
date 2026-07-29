# R2 Exported Robot Description

这里专门放从 R2 SolidWorks 总装导出的 ROS/仿真模型。

当前状态：**尚未有可用导出结果**。`/home/liantian/r2` 里没有发现 `.urdf`、`.xacro` 或 `.sdf`。

已做烟测：

- 用 FreeCAD 1.1.1 尝试直接打开 `英特尔深度相机D435.SLDPRT`、`mid360激光雷达.SLDPRT`、
  `R2底盘二代.SLDASM`。
- 结果失败：FreeCAD 报 `invalid project file` / `no supported file format`。
- 详细报告见 `reports/freecad_solidworks_export_test.md`。

结论：当前 Ubuntu 上不能直接从 SolidWorks 原生 `.SLDPRT/.SLDASM` 导出，需要先在
SolidWorks 侧导出 URDF/Xacro，或至少导出 STEP/STL 作为中间格式。

导出后建议放置：

- `urdf/`: SolidWorks to URDF Exporter 产出的 `.urdf`
- `xacro/`: 手工整理或二次封装后的 `.xacro`
- `meshes/`: STL/DAE/OBJ 等视觉和碰撞网格
- `config/`: frame 命名约定、粗略外参、传感器清单
- `reports/`: `vmb-audit-urdf` 生成的 TF 审计报告

导出前必须确认的 frame：

- `base_link`: 底盘/机器人基准坐标系
- `camera_link`: D435 相机壳体或安装座坐标系
- `camera_optical_frame`: 视觉算法使用的相机光学坐标系
- `lidar_link`: mid360 雷达壳体或安装座坐标系
- `lidar_frame`: 雷达算法/点云使用坐标系
