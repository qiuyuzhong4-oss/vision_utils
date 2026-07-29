# 外部项目复用判断

## 总体结论

这几个项目都能帮上忙，但角色不同：

| 项目 | 最适合复用的能力 | 在本工作台里的定位 |
| --- | --- | --- |
| `freecad.robotcad` | FreeCAD 建模、传感器插入、URDF/Xacro/Gazebo/RViz 模板生成 | 面向 FreeCAD/STEP 路线的上游导出器 |
| `onshape-to-robot` | Onshape 装配按命名约定导出 URDF/SDF/MuJoCo | 面向 Onshape 路线的上游导出器 |
| `turtlebot3` | 已经约束好的基准 URDF 和 TF 树 | 流程冒烟测试和教学样例 |
| `clearpath_common` | 成熟的相机、雷达、IMU、安装座 Xacro 组件 | 视觉传感器库和 overlay 来源 |

第一版 `vision_utils` 不 fork 这些项目的代码，只记录路径、生成配置，并提供审计/覆盖层
工具。这样外部项目升级时不会把工作台拖乱。

## SolidWorks 路线

机械侧如果继续使用 SolidWorks，推荐保持下面的约定：

1. 在装配体里确定底盘基准坐标系，导出后命名为 `base_link`。
2. 给相机、雷达安装处放明确坐标系，命名为 `camera_link`、`camera_optical_frame`、
   `lidar_link`、`laser_frame` 或战队统一命名。
3. 用 SolidWorks to URDF Exporter 导出 URDF/Xacro。
4. 把导出结果放进 `vision_utils/imports/<robot_name>/`。
5. 用 `vmb-audit-urdf` 看 `base_link` 到传感器 frame 的固定变换是否存在、数值是否合理。

工作台暂时不直接解析 `.sldasm` / `.sldprt`，因为 SolidWorks 文件的稳定解析通常依赖
SolidWorks 或商业内核。这个工作台应从已导出的 URDF/Xacro 接入。

## FreeCAD RobotCAD 路线

`freecad.robotcad` 的强项是完整 FreeCAD 工作台：

- 可以建立 link/joint/sensor 结构。
- 可以计算质量、惯量、碰撞模型。
- 可以生成 ROS2 描述包、RViz、Gazebo launch。
- 传感器方向约定明确：传感器正前方是父 joint 的正 X 方向。

它适合用来做“机械侧还没有 SolidWorks 导出器时”的备用路线，或者用 STEP 导入 FreeCAD
后重新整理坐标系。

## Onshape 路线

`onshape-to-robot` 可以直接从 Onshape assembly 生成 URDF/SDF/MuJoCo。关键约定：

- 顶层 assembly 的第一个 instance 会被当成 base link。
- `link_xxx` 用于命名 link。
- `dof_xxx` 用于生成可动关节。
- `frame_xxx` 用于生成自定义 frame。
- `fix_xxx` 用于固定并合并 link。
- 孤立 link 会被固定到 base link，但这通常应该作为 warning 处理。

它更适合云 CAD 协作路线，不是 SolidWorks 原生路线的第一选择。

## Clearpath 传感器库路线

`clearpath_common/clearpath_sensors_description` 已经包含很多视觉组常用组件：

- Intel RealSense D415/D435/D435i/D455/D456
- Luxonis OAK-D
- Stereolabs ZED
- Hokuyo UST
- SICK LMS1xx
- Velodyne VLP-16
- Ouster OS1

这些 Xacro macro 都把传感器用 fixed joint 挂到 `parent_link`。所以适合在机械导出的底盘
上先放一个粗略位置，后续再用算法微调。

## 当前工作台边界

现在已经落地的能力：

- 解析 URDF/Xacro 展开后的 XML。
- 找出 sensor-like frame。
- 计算 `base_link -> sensor_frame` 的 fixed-joint 链路和 xyz/rpy。
- 从 YAML/JSON manifest 生成 Clearpath 传感器 overlay Xacro。

后续建议补的能力：

- RViz 里交互拖动传感器外参，保存为 YAML。
- 根据尺子量测值对比 URDF 外参，输出差值报告。
- 接入相机-LiDAR 标定算法，只允许在粗略外参附近优化。
- 对 SolidWorks 导出的 URDF 做命名规范 lint。

