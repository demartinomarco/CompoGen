# Docker images of the replication environment

One Dockerfile, two variants of the same environment (Ubuntu 24.04, Python 3.12, the `backend/` package
installed, the replication scripts in `/opt/compogen/replication-package/`):

| Image | Variant | Use |
|---|---|---|
| `compogen-replication:cpu` | `VARIANT=cpu` | Level 1; Level 2/3 without embeddings and with slow generation |
| `compogen-replication:cuda` | `VARIANT=cuda` | Level 2/3 on an NVIDIA GPU (CUDA 12.8; llama.cpp built for compute capabilities 7.5–12.0) |

The image holds code and dependencies only. Models, runs and caches live on the host (see the volume
table in [`replication-package/INSTALL.md`](../replication-package/INSTALL.md)), so the container can be
removed at any time.

## Using `run.sh` (recommended)

```bash
docker/run.sh cpu                                                  # installation check
docker/run.sh cpu replication-package/scripts/reproduce_analysis.sh   # Level 1
docker/run.sh gpu replication-package/scripts/download_models.sh subset
docker/run.sh gpu replication-package/scripts/run_subset.sh           # Level 2
docker/run.sh gpu bash                                             # shell in the container
```

`run.sh` builds the image on first use (`BUILD=1` forces a rebuild), runs the container with your user and
group id (files in the mounted folders stay yours) and mounts the host folders given by
`COMPOGEN_MODELS_DIR`, `COMPOGEN_WORK_DIR` and `COMPOGEN_HF_CACHE` (defaults under
`replication-package/`). It reads API keys from the repository-root `.env` and passes `HF_TOKEN` from
your environment.

## Building and running by hand

```bash
# from the repository root
docker build -f docker/Dockerfile -t compogen-replication:cpu .
docker build -f docker/Dockerfile --build-arg VARIANT=cuda -t compogen-replication:cuda .

docker run --rm -it --user "$(id -u):$(id -g)" \
  -v "$PWD/replication-package/models:/models" -v "$PWD/replication-package/work:/work" \
  -v "$PWD/replication-package/hf-cache:/hf" \
  compogen-replication:cpu replication-package/scripts/reproduce_analysis.sh

docker run --rm -it --gpus all --user "$(id -u):$(id -g)" --env-file .env -e HF_TOKEN \
  -v "$PWD/replication-package/models:/models" -v "$PWD/replication-package/work:/work" \
  -v "$PWD/replication-package/hf-cache:/hf" \
  compogen-replication:cuda replication-package/scripts/run_subset.sh
```

or with Compose: `docker compose -f docker/compose.yaml run --rm cpu <command>` (`gpu` for CUDA).

Notes:

- Building takes 10–30 min; most of it is the compilation of `llama-cpp-python` (llama.cpp). Exported
  images (`docker save compogen-replication:cpu | gzip > compogen-replication-cpu.tar.gz`) can be loaded
  with `docker load` without building.
- If your Docker bridge network has no internet access, build with `docker build --network host …`.
- Another GPU generation: `--build-arg CUDA_ARCHITECTURES="<compute capability, e.g. 89>"`.
- The CPU image compiles llama.cpp without CPU-specific instructions (`GGML_NATIVE=OFF`), so it runs
  on any x86-64 machine; ARM (e.g. Apple Silicon) needs the native installation.
- The embedding models load in 4 bit through bitsandbytes, which needs an NVIDIA GPU: the CPU image
  skips the embedding stages of Level 2.
