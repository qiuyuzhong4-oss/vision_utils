# vision_utils

面向视觉组传承的机器人模型工作台。目标不是替代机械侧建模软件，而是把机械导出的
URDF/Xacro 接进视觉侧流程，快速确认 `base_link`、相机、雷达等坐标系是否约束正确，
再进入粗略量尺校验和后续算法精标。

## 第一版工作流

1. 机械侧用 SolidWorks / FreeCAD / Onshape 完成装配和坐标系命名。
2. 导出 URDF 或 Xacro，放到 `imports/<robot_name>/`。
3. 用 `vmb-audit-urdf` 审计固定关节、传感器候选 frame、`base_link` 到传感器的外参。
4. 如果模型缺少相机/雷达，用 `vmb-generate-clearpath-overlay` 生成 Clearpath 传感器
   Xacro 覆盖层。
5. 用 RViz / Gazebo 看 TF 和传感器方向，再用尺子做粗略校验。
6. 把粗略外参写入配置，后续算法只负责小范围微调。

## 这些外部项目怎么复用

- `/home/liantian/freecad.robotcad`: 适合 FreeCAD 内部建模、添加传感器、生成 ROS2
  描述包和 Gazebo/RViz launch。对 SolidWorks 原生装配不是直接入口，但可以吃 STEP。
- `/home/liantian/onshape-to-robot`: 适合 Onshape 装配到 URDF/SDF/MuJoCo。它要求按
  `link_`、`dof_`、`frame_`、`fix_` 等命名约定放 Mate Connector。
- `/home/liantian/turtlebot3`: 作为最小基准模型。`turtlebot3_waffle_pi.urdf` 已经有
  `base_link -> camera_link` 和 `base_link -> base_scan` 的 fixed joint。
- `/home/liantian/clearpath_common`: 作为相机、雷达、安装座的 Xacro 组件库，适合给
  机械导出的底盘模型叠加 D435i、OAK-D、Hokuyo、SICK、Velodyne 等传感器。

更详细的判断见 `docs/project_reuse.md`。

## 安装/构建

```bash
cd /home/liantian/vision_utils
source /opt/ros/humble/setup.bash
colcon build --symlink-install
source install/setup.bash
```

如果要让 Clearpath 的 Xacro include 能被 `xacro` 找到，把外部包也放进同一个 ROS2
工作空间，或者 source 它们所在工作空间的 `install/setup.bash`。

## 快速试跑 TurtleBot3

```bash
cd /home/liantian/vision_utils
python3 src/vision_model_workbench/vision_model_workbench/urdf_audit.py \
  /home/liantian/turtlebot3/turtlebot3_description/urdf/turtlebot3_waffle_pi.urdf \
  --base base_link \
  --targets camera_link base_scan
```

构建后用 ROS2 入口命令：

```bash
source /home/liantian/vision_utils/install/setup.bash
ros2 run vision_model_workbench vmb-audit-urdf \
  /home/liantian/turtlebot3/turtlebot3_description/urdf/turtlebot3_waffle_pi.urdf \
  --base base_link \
  --targets camera_link base_scan
```

不想先构建时，也可以直接用本地 wrapper：

```bash
/home/liantian/vision_utils/bin/vmb-audit-urdf \
  /home/liantian/turtlebot3/turtlebot3_description/urdf/turtlebot3_waffle_pi.urdf \
  --base base_link \
  --targets camera_link base_scan
```

## 生成 Clearpath 传感器覆盖层

```bash
/home/liantian/vision_utils/bin/vmb-generate-clearpath-overlay \
  configs/sensor_overlay.example.yaml \
  --output generated/sensors_overlay.xacro
```

生成的 `generated/sensors_overlay.xacro` 可以被你的主机器人 Xacro include，或者手动复制
其中的 include 和 macro 调用到机械导出的 wrapper 里。

## 已下载的示例模型

- `imports/turtlebot3_waffle_pi`: 本机已有 TurtleBot3 的基准 URDF 入口，适合快速验证工具。
- `imports/MoMo`: 已联网克隆 `TUHH-ITL/MoMo` 的 `humble-perception` 分支，包含 SolidWorks
  CAD 源文件、ROS2 Xacro、展开后的 URDF 和 TF 审计报告。
- `models/raw/r2`: R2 的完整 SolidWorks 原始 CAD 快照，保留 279 个零件和 17 个装配体。
- `models/exported/r2`: R2 导出后的 URDF/Xacro/SDF/mesh 专用目录；当前等待 SolidWorks 导出。

MoMo 的最终审计报告在 `generated/momo_xacro_tf_audit.md`，展开后的 URDF 在
`generated/momo_description.expanded.urdf`。

## 目录约定

- `imports/`: 放机械侧导出的机器人描述包或单文件。
- `generated/`: 放本工作台生成的 overlay、审计报告、外参草稿。
- `configs/`: 放项目路径、传感器清单、粗略外参模板。
- `docs/`: 放传承文档和流程约定。
- `src/vision_model_workbench/`: ROS2 Python 包。

## GitHub 推送

本仓库已经配置为使用 GitHub Deploy Key 推送，远程地址应为：

```bash
git@github.com-vision-utils:qiuyuzhong4-oss/vision_utils.git
```

日常更新代码后，按下面流程提交并推送：

```bash
cd /home/liantian/vision_utils
git status
git add .
git commit -m "update vision utils"
git push
```

如果需要重新确认远程地址：

```bash
git remote -v
```

如果远程地址不是 `github.com-vision-utils`，可以重新设置：

```bash
git remote set-url origin git@github.com-vision-utils:qiuyuzhong4-oss/vision_utils.git
```

本地 SSH 配置依赖 `~/.ssh/config` 中的 `github.com-vision-utils` host，使用的私钥是：

```bash
~/.ssh/vision_utils_deploy_ed25519
```
