from setuptools import find_packages, setup


setup(
    name="podlearn",
    version="0.1.0",
    description="Agent-first podcast transcript insight extractor",
    python_requires=">=3.9",
    package_dir={"": "src"},
    packages=find_packages("src"),
    install_requires=["PyYAML>=6.0"],
    extras_require={
        "dev": [
            "pytest>=8.0.0",
            "ruff>=0.6.0",
            "mypy>=1.11.0",
        ]
    },
    entry_points={"console_scripts": ["podlearn=podlearn.cli:main"]},
)
