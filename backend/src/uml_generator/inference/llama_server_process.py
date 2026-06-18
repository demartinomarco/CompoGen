from __future__ import annotations

import atexit
import contextlib
import os
import signal
import socket
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import IO

from uml_generator.domains.models import ModelConfig


def find_free_port(host: str = "127.0.0.1") -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind((host, 0))
        return int(sock.getsockname()[1])


@dataclass(frozen=True)
class LlamaServerSpec:
    executable: str
    model_path: str
    host: str = "127.0.0.1"
    port: int = 8080
    ctx_size: int | None = 8192
    threads: int | None = None
    n_gpu_layers: int | None = 99
    jinja: bool = True
    reasoning_format: str | None = "deepseek"
    chat_template_file: str | None = None
    extra_args: tuple[str, ...] = ()

    @property
    def base_url(self) -> str:
        return f"http://{self.host}:{self.port}/v1"

    @property
    def health_url(self) -> str:
        return f"http://{self.host}:{self.port}/health"

    def command(self) -> list[str]:
        cmd = [
            self.executable,
            "-m",
            self.model_path,
            "--host",
            self.host,
            "--port",
            str(self.port),
        ]

        if self.ctx_size is not None:
            cmd.extend(["-c", str(self.ctx_size)])

        if self.threads is not None:
            cmd.extend(["-t", str(self.threads)])

        if self.n_gpu_layers is not None:
            cmd.extend(["-ngl", str(self.n_gpu_layers)])

        if self.jinja:
            cmd.append("--jinja")

        if self.reasoning_format is not None:
            cmd.extend(["--reasoning-format", self.reasoning_format])

        if self.chat_template_file is not None:
            cmd.extend(["--chat-template-file", self.chat_template_file])

        cmd.extend(self.extra_args)
        return cmd


class LlamaServerManager:
    """
    Owns one llama-server subprocess at a time.

    It restarts the server when the model path or server-level settings change.
    Request-level settings such as temperature, max_tokens, stop, top_k, etc. do
    not trigger a restart because they are sent per request by LlamaServerClient.
    """

    def __init__(
        self,
        *,
        executable: str = "llama-server",
        host: str = "127.0.0.1",
        port: int = 8080,
        default_ctx_size: int = 8192,
        default_threads: int | None = None,
        default_n_gpu_layers: int = 99,
        jinja: bool = True,
        reasoning_format: str | None = "deepseek",
        chat_template_file: str | None = None,
        extra_args: tuple[str, ...] = (),
        startup_timeout_s: float = 180.0,
        health_timeout_s: float = 2.0,
        log_path: Path | str | None = None,
        stop_at_exit: bool = True,
    ) -> None:
        self.executable = executable
        self.host = host
        self.port = port
        self.default_ctx_size = default_ctx_size
        self.default_threads = default_threads
        self.default_n_gpu_layers = default_n_gpu_layers
        self.jinja = jinja
        self.reasoning_format = reasoning_format
        self.chat_template_file = chat_template_file
        self.extra_args = extra_args
        self.startup_timeout_s = startup_timeout_s
        self.health_timeout_s = health_timeout_s
        self.log_path = Path(log_path) if log_path is not None else None

        self._process: subprocess.Popen[str] | None = None
        self._spec: LlamaServerSpec | None = None
        self._log_handle: IO[str] | None = None

        if stop_at_exit:
            atexit.register(self.stop)

    def ensure_running(self, config: ModelConfig) -> str:
        spec = self.spec_from_config(config)

        if self._spec == spec and self._is_process_alive():
            if self._is_healthy(spec):
                return spec.base_url
            self._wait_until_ready(spec)
            return spec.base_url

        self.stop()
        self.start(spec)
        return spec.base_url

    def spec_from_config(self, config: ModelConfig) -> LlamaServerSpec:
        params = config.llamacpp

        model_path = (
            params.model_path
            if params is not None and params.model_path is not None
            else f"./models/{config.model}.gguf"
        )

        ctx_size = (
            params.n_ctx
            if params is not None and params.n_ctx is not None
            else self.default_ctx_size
        )

        threads = (
            params.n_threads
            if params is not None and params.n_threads is not None
            else self.default_threads
        )

        n_gpu_layers = self.default_n_gpu_layers
        if params is not None and params.cpu:
            n_gpu_layers = 0

        configured_n_gpu_layers = getattr(params, "n_gpu_layers", None)
        if configured_n_gpu_layers is not None:
            n_gpu_layers = configured_n_gpu_layers

        executable = getattr(params, "server_executable", None) or self.executable
        host = getattr(params, "server_host", None) or self.host
        port = getattr(params, "server_port", None) or self.port
        jinja = getattr(params, "server_jinja", None)
        reasoning_format = (
            getattr(params, "server_reasoning_format", None)
            if params is not None
            else None
        )
        chat_template_file = (
            getattr(params, "server_chat_template_file", None)
            if params is not None
            else None
        )
        extra_args = getattr(params, "server_extra_args", None) or self.extra_args

        if port == 0:
            port = find_free_port(host)

        return LlamaServerSpec(
            executable=executable,
            model_path=model_path,
            host=host,
            port=port,
            ctx_size=ctx_size,
            threads=threads,
            n_gpu_layers=n_gpu_layers,
            jinja=self.jinja if jinja is None else bool(jinja),
            reasoning_format=(
                self.reasoning_format
                if reasoning_format is None
                else reasoning_format
            ),
            chat_template_file=chat_template_file or self.chat_template_file,
            extra_args=tuple(extra_args),
        )

    def start(self, spec: LlamaServerSpec) -> None:
        self.stop()

        print("[llama-server] starting")
        print("[llama-server] " + " ".join(spec.command()))

        stdout_target: int | IO[str]
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            self._log_handle = self.log_path.open("a", encoding="utf-8")
            stdout_target = self._log_handle
        else:
            stdout_target = subprocess.DEVNULL

        self._process = subprocess.Popen(
            spec.command(),
            stdout=stdout_target,
            stderr=subprocess.STDOUT,
            text=True,
            start_new_session=(os.name != "nt"),
        )
        self._spec = spec

        self._wait_until_ready(spec)
        print(f"[llama-server] ready at {spec.base_url}")

    def stop(self) -> None:
        process = self._process
        self._process = None
        self._spec = None

        if process is not None and process.poll() is None:
            print("[llama-server] stopping")

            with contextlib.suppress(Exception):
                if os.name != "nt":
                    os.killpg(process.pid, signal.SIGTERM)
                else:
                    process.terminate()

            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                with contextlib.suppress(Exception):
                    if os.name != "nt":
                        os.killpg(process.pid, signal.SIGKILL)
                    else:
                        process.kill()
                process.wait(timeout=15)

        if self._log_handle is not None:
            with contextlib.suppress(Exception):
                self._log_handle.close()
            self._log_handle = None

    def close(self) -> None:
        self.stop()

    def _is_process_alive(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def _wait_until_ready(self, spec: LlamaServerSpec) -> None:
        deadline = time.monotonic() + self.startup_timeout_s

        while time.monotonic() < deadline:
            if self._process is not None and self._process.poll() is not None:
                raise RuntimeError(
                    "llama-server exited before becoming ready. "
                    f"Command was: {' '.join(spec.command())}"
                )

            if self._is_healthy(spec):
                return

            time.sleep(0.5)

        raise TimeoutError(
            "llama-server did not become ready within "
            f"{self.startup_timeout_s:.1f}s. Command was: {' '.join(spec.command())}"
        )

    def _is_healthy(self, spec: LlamaServerSpec) -> bool:
        try:
            with urllib.request.urlopen(
                spec.health_url,
                timeout=self.health_timeout_s,
            ) as response:
                return 200 <= int(response.status) < 300
        except urllib.error.HTTPError:
            return False
        except OSError:
            return False

    def __enter__(self) -> LlamaServerManager:
        return self

    def __exit__(self, *exc: object) -> None:
        self.stop()