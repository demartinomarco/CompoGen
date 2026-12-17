#!/usr/bin/env bash
# Check the installation (~1 min, no models needed): Python packages, llama.cpp and GPU support,
# the unit tests of the evaluation code, and one diagram parsed and measured end to end.
source "$(dirname "${BASH_SOURCE[0]}")/_common.sh"

log "Python environment ($PYTHON)"
"$PYTHON" - <<'PY'
import importlib, sys
print(f"Python {sys.version.split()[0]}")
for name in ["uml_generator", "llama_cpp", "torch", "sentence_transformers", "codebleu", "isographs",
             "pandas", "matplotlib", "scipy", "sklearn", "seaborn", "huggingface_hub"]:
    module = importlib.import_module(name)
    print(f"  {name:<22} {getattr(module, '__version__', 'ok')}")
import llama_cpp, torch
gpu_llama = llama_cpp.llama_supports_gpu_offload()
print(f"  llama.cpp GPU offload : {gpu_llama}")
print(f"  PyTorch CUDA          : {torch.cuda.is_available()}"
      + (f" ({torch.cuda.get_device_name(0)})" if torch.cuda.is_available() else
         "  -> embedding metrics need an NVIDIA GPU (Level 2 skips them without one)"))
if torch.cuda.is_available() and not gpu_llama:
    print("  WARNING: a GPU is available but llama-cpp-python was built without CUDA, so generation and\n"
          "           LLM judging run on the CPU (slow). Use the gpu image or reinstall it with\n"
          "           CMAKE_ARGS=\"-DGGML_CUDA=on\" pip install --force-reinstall --no-cache-dir llama-cpp-python==0.3.20")
PY

log "Unit tests of the parser, heuristics, prompts and result export"
cd "$BACKEND_DIR"
COMPOGEN_ENV_FILE=/dev/null "$PYTHON" -m pytest -q -p no:cacheprovider \
  tests/plantum_parser_test.py tests/heuristics_test.py tests/prompt_builder_test.py \
  tests/extract_eval_matrix_test.py tests/llm_eval_generator_filter_test.py \
  tests/local_generation_rerun_test.py tests/build_survey_test.py

log "Parse a reference diagram of the dataset and compute its architecture heuristics"
"$PYTHON" - <<'PY'
from pathlib import Path
from uml_generator.evalutation.heuristics import compute_heuristics_from_text
from uml_generator.evalutation.plantuml_parser.parser import Parser
text = Path("resources/data/se2_exams/20200904/diagrams/component_00_base.puml").read_text()
diagram = Parser(text=text).parse()
h = compute_heuristics_from_text(text)
print(f"se2_exams/20200904 (base 0): parsed; {int(h['num_components'])} components, "
      f"{int(h['num_interfaces'])} interfaces, {int(h['num_connectors'])} connectors, modularity {h['modularity']:.2f}")
PY

models=$(ls "$COMPOGEN_MODELS_DIR"/*.gguf 2>/dev/null | wc -l || true)
log "Installation OK. GGUF files in $COMPOGEN_MODELS_DIR: $models"
echo "Next: replication-package/scripts/reproduce_analysis.sh   (Level 1, ~1 min)"
