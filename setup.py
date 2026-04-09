from setuptools import setup, find_packages

setup(
    name="melody-viz",
    version="0.1.0",
    description="Music-to-3D-Animation: glowing balls bounce on musical notes in Blender",
    author="Di Wang",
    packages=find_packages(),
    python_requires=">=3.9",
    install_requires=[
        "basic-pitch>=0.3.0",
        "pretty_midi>=0.2.10",
        "numpy>=1.21.0",
        "librosa>=0.10.0",
        "soundfile>=0.12.0",
    ],
    entry_points={
        "console_scripts": [
            "melody-viz=melody_viz.cli:main",
        ],
    },
)
