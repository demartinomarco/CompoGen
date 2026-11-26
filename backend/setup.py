from setuptools import find_packages, setup

with open("src/requirements.txt", "r", encoding="utf-8") as fh:
    requirements = [
        line.strip() for line in fh if line.strip() and not line.startswith("#")
    ]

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
            "uml-experiment=uml_generator.tools.run_experiments.__main__:main",
            "uml-remote-experiment=uml_generator.tools.run_remote_experiments.__main__:main",
            "uml-remote-experiment-gemini=uml_generator.tools.run_gemini_experiments.__main__:main",
            "uml-remote-experiment-mistral=uml_generator.tools.run_mistral_experiments.__main__:main",
            "uml-remote-experiment-chatgpt=uml_generator.tools.run_chatgpt_experiments.__main__:main",
            "uml-syntax-check=uml_generator.tools.run_syntax_check.__main__:main",
            "uml-embeddings=uml_generator.tools.run_embeddings.__main__:main",
            "uml-similarity-mask=uml_generator.tools.run_graph_similarity_mask.__main__:main",
            "uml-similarity-calibration-mask=uml_generator.tools.run_graph_similarity_calibration_mask.__main__:main",
            "uml-similarity-calibration=uml_generator.tools.run_graph_similarity_calibration.__main__:main",
            "uml-embeddings-calibration=uml_generator.tools.run_embedding_calibration.__main__:main",
            "uml-similarity=uml_generator.tools.run_graph_similarity.__main__:main",
            "uml-results=uml_generator.tools.extract_eval.__main__:main",
            "uml-llm-eval=uml_generator.tools.run_llm_eval.__main__:main",
            "uml-llm-eval-calibration=uml_generator.tools.run_llm_eval_calibration.__main__:main",
            "uml-llm-eval-calibration-gemini=uml_generator.tools.run_llm_eval_calibration_gemini.__main__:main",
            "uml-llm-eval-calibration-openai=uml_generator.tools.run_llm_eval_calibration_openai.__main__:main",
            "uml-llm-eval-calibration-mistral=uml_generator.tools.run_llm_eval_calibration_mistral.__main__:main",
            "uml-llm-eval-gemini=uml_generator.tools.run_llm_eval_gemini.__main__:main",
            "uml-llm-eval-chatgpt=uml_generator.tools.run_llm_eval_chatgpt.__main__:main",
            "uml-llm-eval-mistral=uml_generator.tools.run_llm_eval_mistral.__main__:main",
            "uml-code-bleu-mistral=uml_generator.tools.run_code_bleu.__main__:main",
            "uml-code-bleu-calibration=uml_generator.tools.run_codebleu_calibration.__main__:main",
            "uml-api=uml_generator.tools.serve_api.__main__:main",
            "uml-check-generations=uml_generator.tools.check_generation_integrity.__main__:main",
            "uml-build-survey=uml_generator.tools.build_survey.__main__:main",
            "uml-smoke-test=uml_generator.tools.run_smoke_test.__main__:main",
        ],
    },
    include_package_data=True,
    keywords="uml llm code-generation plantuml",
)
