# Model Storage

模型按生命周期分开存放：

- `raw/`: 机械侧原始模型。这里保留 SolidWorks、STEP、FreeCAD、Onshape 导出前的源数据。
- `exported/`: 视觉/ROS 可用模型。这里放 URDF、Xacro、SDF、mesh、TF 审计报告和标定配置。

约定：

- 不在 `raw/` 里手改机械源模型，除非明确是建模修复。
- 不把未导出的 `.SLDPRT` / `.SLDASM` 当作 ROS 模型使用。
- 一个机器人建议同时有 `models/raw/<robot>/manifest.yaml` 和
  `models/exported/<robot>/manifest.yaml`。

