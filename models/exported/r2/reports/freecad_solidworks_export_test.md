# R2 FreeCAD Export Smoke Test

## Result

当前 Ubuntu 机器上的 FreeCAD 1.1.1 **不能直接从 R2 的 SolidWorks 原生文件导出**。

测试时间对应当前工作台状态：

- FreeCAD: `1.1.1`, revision `44227 +647`
- Raw CAD path: `/home/liantian/vision_utils/models/raw/r2/solidworks`
- Test output dir: `/home/liantian/vision_utils/models/exported/r2/test_exports`
- JSON log: `/home/liantian/vision_utils/models/exported/r2/reports/freecad_solidworks_export_test.json`

## Files Tested

| File | Type | FreeCAD.openDocument | Import.open | Export output |
| --- | --- | --- | --- | --- |
| `英特尔深度相机D435.SLDPRT` | SolidWorks part | Failed: invalid project file | Failed: no supported file format | None |
| `mid360激光雷达.SLDPRT` | SolidWorks part | Failed: invalid project file | Failed: no supported file format | None |
| `R2底盘二代.SLDASM` | SolidWorks assembly | Failed: invalid project file | Failed: no supported file format | None |

## Interpretation

The raw R2 files are valid CAD source assets, but this Ubuntu FreeCAD setup cannot import native
`.SLDPRT` / `.SLDASM` files. Therefore it cannot produce STEP/STL/URDF/Xacro from these files
directly.

This does not mean the R2 model is unusable. It means the first export step must happen in a tool
that can read SolidWorks native assemblies, preferably SolidWorks itself.

## Required Next Step

Use SolidWorks on the mechanical side:

1. Open the correct top-level assembly, likely `R2底盘二代.SLDASM` or `装配体4.SLDASM`.
2. Confirm D435 and mid360 are actually assembled in the top-level model.
3. Define or verify coordinate systems:
   - `base_link`
   - `camera_link`
   - `camera_optical_frame`
   - `lidar_link`
   - `lidar_frame`
4. Use SolidWorks to URDF Exporter to export URDF/Xacro and meshes.
5. Put outputs under `/home/liantian/vision_utils/models/exported/r2/`.
6. Run:

```bash
/home/liantian/vision_utils/bin/vmb-audit-urdf \
  /home/liantian/vision_utils/models/exported/r2/urdf/<exported_robot>.urdf \
  --base base_link \
  --targets camera_link camera_optical_frame lidar_link lidar_frame
```

