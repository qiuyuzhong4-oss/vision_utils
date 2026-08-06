# vision_utils

面向 SolidWorks/sw2robot 导出 URDF 的机器人语义坐标系工作台。原始 URDF 保持只读，
本项目负责建立元件索引、选择语义 frame、计算相对坐标并生成 YAML。

## c_description 配置

当前真实模型配置在
[`configs/c_description.workbench.yaml`](configs/c_description.workbench.yaml)，主要包含：

- description 包路径、URDF 路径及额外 `package://` 路径映射；
- 作为基准的原始 link、对外 frame 名和基准点局部偏移；
- revolute/prismatic joint 在坐标计算时采用的位置；
- 所选元件的原始 link、语义 frame 名和局部坐标系偏移；
- 点击 link 与点击 mesh 文件时的选择、高亮和透明度设置；
- mesh、URDF 树和关节限位检查策略；
- 三维界面使用彩色 DAE，或使用更轻的 collision STL 代理；
- 坐标 YAML 与元件双向索引的输出路径。

## 使用

只检查配置和模型：

```bash
bin/vmb-workbench configs/c_description.workbench.yaml --check
```

按 link 或 mesh 文件名查找元件：

```bash
bin/vmb-workbench configs/c_description.workbench.yaml --list mid360
```

生成语义坐标 YAML 和交互界面要使用的元件索引：

```bash
bin/vmb-workbench configs/c_description.workbench.yaml
```

默认输出：

- `generated/c_description/semantic_frames.yaml`
- `generated/c_description/component_index.json`

索引同时保存 `link -> mesh` 与 `mesh -> 所有 link 实例`，因此后续界面可以做到点击
三维元件只高亮当前实例，点击 mesh 文件则高亮它的全部装配实例。

## 原有 TF 审计

```bash
bin/vmb-audit-urdf \
  /home/liantian/桌面/c_description/urdf/c_description.urdf \
  --base base_link
```

交互界面和 CLI 共用这一套配置、URDF 解析及坐标计算代码。

## 交互式三维界面

```bash
bin/vmb-workbench-web configs/c_description.workbench.yaml
```

浏览器会打开 `http://127.0.0.1:8765/`，可以：

- 在模型上点击一个 link 实例并高亮；
- 在左侧直接切换带 SolidWorks 配色的 visual DAE 与快速 collision STL；
- 在左侧点击 mesh 文件，高亮引用它的全部装配实例；
- 在零件密集处连续点击同一点，轮换选择射线下的重叠 link；
- 根据 `ui.selection.focus_on_select` 在点击 link 后自动聚焦（也可双击强制聚焦）；
- 把选中元件设置为坐标基准；
- 把当前选中元件加入坐标导出列表，默认沿用原始 link 名称，也可填写对外名称；
- 在高级设置中按需填写局部 xyz/rpy 偏移（通常保持为零）；
- 拖动或输入三个移动关节的位置，并同步用于坐标计算；
- 保存工作台配置并重新生成语义坐标 YAML。

`viewer.allow_joint_dragging` 默认为 `false`，避免关节控件的黄色悬停与元件选择混淆；
需要直接拖动旋转/移动关节时可改为 `true` 后刷新页面。

设置基准、添加元件、调整关节和局部偏移都只修改工作台 YAML 与生成结果，绝不改写
SolidWorks 导出的原始 URDF。

界面的 Three.js 和 `urdf-loader` 当前从 unpkg CDN 加载，因此首次打开需要网络；模型、
配置和保存接口都只由本机 `127.0.0.1` 服务提供。
