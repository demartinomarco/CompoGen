from setuptools import find_packages, setup

with open("src/requirements.txt", "r", encoding="utf-8") as fh:
    requirements = [line.strip() for line in fh if line.strip() and not line.startswith("#")]

setup(
    name="uml-generator",
    version="0.1.0",
    author="Marco Demartino",
    author_email="marco.demartino@student.kit.edu.com",
    description="A tool for generating UML diagrams from natural language descriptions using LLMs",
    packages=find_packages(where="src"),
    package_dir={"": "src"},
    classifiers=[
        "Development Status :: 3 - Alpha",
        "Intended Audience :: Developers",
        "Topic :: Software Development :: Code Generators",
        "License :: OSI Approved :: BSD License",
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.8",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
    ],
    python_requires=">=3.8",
    install_requires=requirements,
    entry_points={
        "console_scripts": [
            "uml-experiment=uml_generator.tools.run_experiment.__main__:main",
            "uml-grid-experiment=uml_generator.tools.run_grid_experiments.__main__:main",
            "uml-evaluate=uml_generator.tools.run_evaluation.__main__:main",
        ],
    },
    include_package_data=True,
    keywords="uml llm code-generation plantuml",
)
