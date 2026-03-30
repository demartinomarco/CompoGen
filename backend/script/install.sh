#!/usr/bin/env bash
set -euo pipefail

ENV_NAME="${1:-uml312}"
PYTHON_VERSION="${PYTHON_VERSION:-3.12}"
CUDA_WHEEL_INDEX="${CUDA_WHEEL_INDEX:-https://abetlen.github.io/llama-cpp-python/whl/cu121}"

export CONDA_PKGS_DIRS="${HOME}/.conda/pkgs"
export CONDA_ENVS_DIRS="${HOME}/.conda/envs"
export CONDA_BLD_PATH="${HOME}/.conda/bld"
export CONDARC="${HOME}/.condarc"

mkdir -p "${CONDA_PKGS_DIRS}" "${CONDA_ENVS_DIRS}" "${CONDA_BLD_PATH}"

cat > "${CONDARC}" <<'EOF'
pkgs_dirs:
  - ~/.conda/pkgs
envs_dirs:
  - ~/.conda/envs
EOF

source "$(conda info --base)/etc/profile.d/conda.sh"

if conda env list | awk '{print $1}' | grep -qx "${ENV_NAME}"; then
  echo "Environment '${ENV_NAME}' already exists."
else
  echo "Creating environment '${ENV_NAME}' with Python ${PYTHON_VERSION}..."
  mamba create -n "${ENV_NAME}" "python=${PYTHON_VERSION}" -y
fi

conda activate "${ENV_NAME}"

echo "Upgrading pip..."
pip install --upgrade pip

echo "Installing CUDA-enabled llama-cpp-python..."
pip install llama-cpp-python --extra-index-url "${CUDA_WHEEL_INDEX}"

echo "Locating CUDA libraries from uv cache..."
mapfile -t CUDA_LIB_DIRS < <(
  (
    find /opt/cache/uv -name "libcudart.so.12" -printf '%h\n' 2>/dev/null || true
    find /opt/cache/uv -name "libcublas.so.12" -printf '%h\n' 2>/dev/null || true
    find /opt/cache/uv -name "libcublasLt.so.12" -printf '%h\n' 2>/dev/null || true
    find /opt/cache/uv -name "libcuda.so*" -printf '%h\n' 2>/dev/null || true
    find /opt/cache/uv -name "libnvrtc.so*" -printf '%h\n' 2>/dev/null || true
  ) | sort -u
)

if [ "${#CUDA_LIB_DIRS[@]}" -eq 0 ]; then
  echo "ERROR: No CUDA library directories found under /opt/cache/uv" >&2
  exit 1
fi

echo "Found CUDA lib dirs:"
printf '  %s\n' "${CUDA_LIB_DIRS[@]}"

mkdir -p "${CONDA_PREFIX}/lib"

echo "Creating symlinks in ${CONDA_PREFIX}/lib ..."
for libdir in "${CUDA_LIB_DIRS[@]}"; do
  while IFS= read -r -d '' sofile; do
    base="$(basename "${sofile}")"
    ln -sfn "${sofile}" "${CONDA_PREFIX}/lib/${base}"

    real="$(readlink -f "${sofile}")"
    real_base="$(basename "${real}")"
    ln -sfn "${real}" "${CONDA_PREFIX}/lib/${real_base}"
  done < <(find "${libdir}" -maxdepth 1 -type f \( -name "*.so" -o -name "*.so.*" \) -print0)
done

mkdir -p "${CONDA_PREFIX}/etc/conda/activate.d"
cat > "${CONDA_PREFIX}/etc/conda/activate.d/cuda_libs.sh" <<EOF
#!/usr/bin/env bash
export LD_LIBRARY_PATH="${CONDA_PREFIX}/lib:\${LD_LIBRARY_PATH:-}"
EOF
chmod +x "${CONDA_PREFIX}/etc/conda/activate.d/cuda_libs.sh"

export LD_LIBRARY_PATH="${CONDA_PREFIX}/lib:${LD_LIBRARY_PATH:-}"

echo
echo "Linked key CUDA libs:"
find "${CONDA_PREFIX}/lib" -maxdepth 1 \
  \( -name "libcudart.so*" -o -name "libcublas.so*" -o -name "libcublasLt.so*" -o -name "libcuda.so*" -o -name "libnvrtc.so*" \) \
  | sort

echo
echo "Verifying llama.cpp GPU support..."
python - <<'PY'
from llama_cpp import llama_cpp
print("supports_gpu_offload:", llama_cpp.llama_supports_gpu_offload())
print(llama_cpp.llama_print_system_info().decode("utf-8", "ignore"))
PY