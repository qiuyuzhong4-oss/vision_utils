from setuptools import setup

package_name = "vision_model_workbench"

setup(
    name=package_name,
    version="0.1.0",
    packages=[package_name],
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml"]),
        (f"share/{package_name}/config", ["config/sensor_catalog.yaml"]),
        (f"share/{package_name}/launch", ["launch/display_description.launch.py"]),
    ],
    install_requires=["setuptools"],
    zip_safe=True,
    maintainer="liantian",
    maintainer_email="liantian@example.com",
    description="Robot description audit and camera/lidar extrinsic drafting tools.",
    license="MIT",
    entry_points={
        "console_scripts": [
            "vmb-audit-urdf = vision_model_workbench.urdf_audit:main",
            "vmb-generate-clearpath-overlay = vision_model_workbench.clearpath_overlay:main",
        ],
    },
)

