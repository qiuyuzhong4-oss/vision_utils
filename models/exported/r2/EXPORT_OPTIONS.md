# R2 Export Options

## 1. Tested on this Ubuntu: native SolidWorks import failed

FreeCAD 1.1.1 was tested against:

- `英特尔深度相机D435.SLDPRT`
- `mid360激光雷达.SLDPRT`
- `R2底盘二代.SLDASM`

Result: FreeCAD cannot directly import these native SolidWorks files on this machine.
See `reports/freecad_solidworks_export_test.md`.

## 2. Practical Windows route: SolidWorks to URDF Exporter

Use this when mechanical already uses SolidWorks.

Required mechanical-side work:

1. Open the correct top-level assembly.
2. Confirm D435 and mid360 are mounted in that assembly.
3. Define coordinate systems / links:
   - `base_link`
   - `camera_link`
   - `camera_optical_frame`
   - `lidar_link`
   - `lidar_frame`
4. Export URDF and meshes with SolidWorks to URDF Exporter.
5. Copy exported files into:
   - `urdf/`
   - `xacro/`
   - `meshes/`
6. Run `vmb-audit-urdf`.

This is the highest-fidelity route because it preserves the actual SolidWorks assembly source.

## 3. Cloud CAD route: Onshape import + onshape-to-robot

Prepared package:

- `onshape_import/r2_solidworks_native_pack.zip`

Use it as a SolidWorks assembly import package in Onshape. After import, create/verify the mate
connectors and frame naming conventions required by `onshape-to-robot`.

Templates:

- `onshape_import/config.template.json`
- `onshape_import/.env.template`

This route can work, but it still needs Onshape API keys and assembly cleanup/naming in Onshape.

## 4. Immediate ROS-side workaround: rough sensor frame model

Already created:

- `rough_model/r2_rough_sensor_frames.urdf.xacro`
- `urdf/r2_rough_sensor_frames.urdf`
- `reports/r2_rough_sensor_frames_audit.md`

This does not use CAD geometry. It only creates the TF structure needed by vision code:

- `base_link -> camera_link -> camera_optical_frame`
- `base_link -> lidar_link -> lidar_frame`

Use this now to run the calibration workflow, then replace it when the real CAD export arrives.
