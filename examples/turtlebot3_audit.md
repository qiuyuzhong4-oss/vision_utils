# TurtleBot3 Waffle Pi audit command

```bash
python3 /home/liantian/vision_utils/src/vision_model_workbench/vision_model_workbench/urdf_audit.py \
  /home/liantian/turtlebot3/turtlebot3_description/urdf/turtlebot3_waffle_pi.urdf \
  --base base_link \
  --targets camera_link camera_rgb_optical_frame base_scan
```

Expected important frames:

- `base_link -> camera_link`: fixed joint from chassis to camera body.
- `camera_link -> camera_rgb_frame -> camera_rgb_optical_frame`: fixed optical-frame chain.
- `base_link -> base_scan`: fixed joint from chassis to 2D lidar scan frame.

