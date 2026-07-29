from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument
from launch.actions import OpaqueFunction
from launch.substitutions import Command, LaunchConfiguration
from launch_ros.actions import Node
from launch_ros.parameter_descriptions import ParameterValue


def generate_launch_description():
    model = LaunchConfiguration("model")
    rviz_config = LaunchConfiguration("rviz_config")

    def launch_setup(context, *args, **kwargs):
        robot_description = ParameterValue(
            Command(["xacro ", model]),
            value_type=str,
        )
        rviz_args = []
        rviz_config_path = rviz_config.perform(context)
        if rviz_config_path:
            rviz_args = ["-d", rviz_config_path]

        return [
            Node(
                package="robot_state_publisher",
                executable="robot_state_publisher",
                parameters=[{"robot_description": robot_description}],
                output="screen",
            ),
            Node(
                package="joint_state_publisher_gui",
                executable="joint_state_publisher_gui",
                output="screen",
            ),
            Node(
                package="rviz2",
                executable="rviz2",
                arguments=rviz_args,
                output="screen",
            ),
        ]

    return LaunchDescription(
        [
            DeclareLaunchArgument(
                "model",
                description="Absolute path to a URDF/Xacro file.",
            ),
            DeclareLaunchArgument(
                "rviz_config",
                default_value="",
                description="Optional RViz config path.",
            ),
            OpaqueFunction(function=launch_setup),
        ]
    )
