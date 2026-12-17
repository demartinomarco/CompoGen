# Installation

Two options: the Docker image (recommended: no compilation on your machine beyond the image build) or a
native Python 3.12 environment. Both end with the same installation check.

Disk space: ~2 GB for the repository and the extracted results, plus the models you download
(Level 2: ~13 GB, Level 3: ~140 GB).

## Option A — Docker (recommended)

Requirements: Linux x86-64, Docker 24+ with the Compose plugin. For the GPU image, an NVIDIA GPU, a
driver supporting CUDA 12.8 (≥ 570) and the
[NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/latest/install-guide.html).

```bash
git clone -b dev-icsa https://github.com/demartinomarco/CompoGen.git && cd CompoGen
docker/run.sh cpu          # builds compogen-replication:cpu on first use, then runs the installation check
docker/run.sh gpu          # the same with the CUDA image (compogen-replication:cuda)
```

`docker/run.sh <cpu|gpu> <command>` runs any command in the container, as your user, with the repository
code inside the image and three host folders mounted:

| Host folder (default) | In the container | Content |
|---|---|---|
| `replication-package/models/` (`$COMPOGEN_MODELS_DIR`) | `/models` | GGUF model files |
| `replication-package/work/` (`$COMPOGEN_WORK_DIR`) | `/work` | working directories and results of the runs |
| `replication-package/hf-cache/` (`$COMPOGEN_HF_CACHE`) | `/hf` | Hugging Face cache (embedding models) |

Building takes 10–30 min, mostly the compilation of llama.cpp (`llama-cpp-python`); the CPU image is
~2 GB, the CUDA image ~13 GB (25 min to build on a 24-thread laptop CPU). More details, and building without `run.sh`: [`docker/README.md`](../docker/README.md).

API keys (only for API models, Level 3) go in a `.env` file at the repository root, which the container
reads: `OPENAI_API_KEY=…`, `GEMINI_API_KEY=…`, `MISTRAL_API_KEY=…`. The Hugging Face token for the
gated Gemma models is passed from the host environment: `export HF_TOKEN=…` before `docker/run.sh`.
A token saved with `hf auth login` (in `~/.cache/huggingface/`) is not visible in the container: export
`HF_TOKEN`, or copy that `token` file to `replication-package/hf-cache/token`.

## Option B — native Python

Requirements: Python 3.12, a C/C++ toolchain and CMake (to compile `llama-cpp-python`), git.
For GPU generation, the CUDA toolkit (12.x) to compile llama.cpp with CUDA.

```bash
git clone -b dev-icsa https://github.com/demartinomarco/CompoGen.git && cd CompoGen
python3.12 -m venv .venv && source .venv/bin/activate
pip install --upgrade pip setuptools wheel

# llama.cpp bindings: with CUDA (NVIDIA GPU) ...
CMAKE_ARGS="-DGGML_CUDA=on" pip install llama-cpp-python==0.3.20
# ... or CPU only:  pip install llama-cpp-python==0.3.20

pip install -r backend/src/requirements.txt -r replication-package/requirements-analysis.txt
pip install --no-deps -e backend
```

The scripts use `.venv/bin/python` at the repository root if it exists, else `python3` on the `PATH`;
set `PYTHON=/path/to/python` to choose another interpreter.

Level 1 needs no GPU and no models, but it uses the backend package (the text-complexity notebook parses
the reference diagrams) and NLTK data (`punkt_tab`, `cmudict`), which `reproduce_analysis.sh` downloads once
if missing. The Docker images include the NLTK data, so Level 1 runs there without network access.

## Check the installation (~1 minute)

```bash
replication-package/scripts/check_install.sh          # or: docker/run.sh cpu
```

It prints the versions of the main packages, whether llama.cpp and PyTorch see a GPU, runs the unit tests
of the PlantUML parser, heuristics, prompt builder and result export, and parses a dataset diagram.
Expected output (end; versions and GPU lines depend on the machine):

```
  llama.cpp GPU offload : True
  PyTorch CUDA          : True (NVIDIA ...)
...
63 passed, 145 subtests passed in 0.85s
...
se2_exams/20200904 (base 0): parsed; 9 components, 9 interfaces, 11 connectors, modularity 0.21
[..] Installation OK. GGUF files in /models: 0
Next: replication-package/scripts/reproduce_analysis.sh   (Level 1, ~1 min)
```

Then continue with [README.md](README.md) (Level 1).
