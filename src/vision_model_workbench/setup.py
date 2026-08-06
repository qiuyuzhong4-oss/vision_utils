from setuptools import setup

package_name = "vision_model_workbench"

setup(
    name=package_name,
    version="0.1.0",
    packages=[package_name],
    package_data={package_name: ["web/*.html"]},
    data_files=[
        ("share/ament_index/resource_index/packages", [f"resource/{package_name}"]),
        (f"share/{package_name}", ["package.xml"]),
        (f"share/{package_name}/launch", ["launch/display_description.launch.py"]),
    ],
    install_requires=["setuptools", "PyYAML>=5.4"],
    zip_safe=True,
    maintainer="liantian",
    maintainer_email="liantian@example.com",
    description="Interactive robot component indexing and semantic-frame tools.",
    license="MIT",
    entry_points={
        "console_scripts": [
            "vmb-audit-urdf = vision_model_workbench.urdf_audit:main",
            "vmb-workbench = vision_model_workbench.workbench:main",
            "vmb-workbench-web = vision_model_workbench.web_server:main",
        ],
    },
)
