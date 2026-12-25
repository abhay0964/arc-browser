"""CPU-only local LLM client using llama.cpp (llama-cpp-python or llama-cli)."""

from __future__ import annotations

import gc
import json
import os
import re
import shutil
import subprocess
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from arc.utils.config import get_settings
from arc.utils.logging import get_logger
from arc.utils.system import inspect_system

logger = get_logger(__name__)


@dataclass
class LLMResponse:
    ok: bool
    text: str = ""
    backend: str = ""
    model_path: str = ""
    elapsed_ms: int = 0
    error: str | None = None

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


def find_llama_cli() -> str | None:
    """Locate CPU-only llama-cli / main binary from llama.cpp."""
    settings = get_settings()
    if settings.arc_llama_cli_path and Path(settings.arc_llama_cli_path).is_file():
        return settings.arc_llama_cli_path

    candidates = [
        settings.arc_base_dir / "vendor" / "llama.cpp" / "build" / "bin" / "llama-cli",
        settings.arc_base_dir / "llama.cpp" / "build" / "bin" / "llama-cli",
        Path("/usr/local/bin/llama-cli"),
    ]
    for c in candidates:
        if c.is_file() and os.access(c, os.X_OK):
            return str(c)

    which_cli = shutil.which("llama-cli")
    if which_cli:
        return which_cli
    return None


def find_gguf_model() -> Path | None:
    """Find configured GGUF model or the first valid .gguf file in models/."""
    settings = get_settings()
    if settings.arc_llm_model_path:
        p = settings.resolve_path(settings.arc_llm_model_path)
        if p.is_file() and p.stat().st_size > 1024 * 1024:
            return p

    models_dir = settings.models_dir
    if models_dir.exists():
        ggufs = sorted(
            [p for p in models_dir.glob("*.gguf") if p.is_file() and p.stat().st_size > 1024 * 1024]
        )
        if ggufs:
            return ggufs[0]
    return None


def _python_llama_available() -> bool:
    try:
        import llama_cpp  # noqa: F401

        return True
    except Exception:
        return False


class LocalLLMClient:
    """Manages CPU-only llama.cpp inference with strict resource limits and on-demand loading."""

    def __init__(self) -> None:
        self.settings = get_settings()
        self._model: Any = None
        self._loaded_path: str = ""

    def status(self) -> dict[str, Any]:
        model_path = find_gguf_model()
        cli_path = find_llama_cli()
        py_avail = _python_llama_available()
        sys_info = inspect_system(self.settings.arc_base_dir)
        backend = self._resolve_backend(py_avail, cli_path)

        return {
            "enabled": self.settings.arc_llm_enabled,
            "gpu_mode": "disabled (CPU-only)",
            "backend": backend,
            "llama_cpp_python_available": py_avail,
            "llama_cli_path": cli_path,
            "model_found": model_path is not None,
            "model_path": str(model_path) if model_path else None,
            "model_size_mb": round(model_path.stat().st_size / (1024 * 1024), 1)
            if model_path
            else 0.0,
            "n_ctx": self.settings.arc_llm_n_ctx,
            "n_threads": min(self.settings.arc_llm_n_threads, sys_info.cpu_cores),
            "max_tokens": self.settings.arc_llm_max_tokens,
            "timeout_sec": self.settings.arc_llm_timeout_sec,
            "unload_after_use": self.settings.arc_llm_unload_after_use,
            "ready_to_test": bool(
                self.settings.arc_llm_enabled and model_path and backend != "none"
            ),
        }

    def _resolve_backend(self, py_avail: bool, cli_path: str | None) -> str:
        pref = self.settings.arc_llm_backend.lower()
        if pref == "python" and py_avail:
            return "python"
        if pref == "cli" and cli_path:
            return "cli"
        if py_avail:
            return "python"
        if cli_path:
            return "cli"
        return "none"

    def unload(self) -> None:
        """Explicitly release model memory."""
        if self._model is not None:
            try:
                del self._model
            except Exception:
                pass
            self._model = None
            self._loaded_path = ""
            gc.collect()

    def generate(
        self,
        prompt: str,
        *,
        max_tokens: int | None = None,
        temperature: float | None = None,
        timeout_sec: int | None = None,
    ) -> LLMResponse:
        """Run CPU-only inference on demand with timeout and optional unload."""
        if not self.settings.arc_llm_enabled:
            return LLMResponse(ok=False, error="Local LLM is disabled (ARC_LLM_ENABLED=false).")

        model_path = find_gguf_model()
        if not model_path:
            return LLMResponse(
                ok=False,
                error="No GGUF model found in models/. Run install.sh or set ARC_LLM_MODEL_PATH.",
            )

        py_avail = _python_llama_available()
        cli_path = find_llama_cli()
        backend = self._resolve_backend(py_avail, cli_path)
        if backend == "none":
            return LLMResponse(
                ok=False,
                error="Neither llama-cpp-python nor llama-cli is installed.",
            )

        n_tokens = max_tokens or self.settings.arc_llm_max_tokens
        temp = self.settings.arc_llm_temperature if temperature is None else temperature
        timeout = timeout_sec or self.settings.arc_llm_timeout_sec
        sys_info = inspect_system(self.settings.arc_base_dir)
        threads = max(1, min(self.settings.arc_llm_n_threads, sys_info.cpu_cores))

        if backend == "cli" and cli_path:
            return self._generate_cli(
                cli_path, model_path, prompt, n_tokens, temp, threads, timeout
            )
        return self._generate_python(model_path, prompt, n_tokens, temp, threads)

    def _generate_cli(
        self,
        cli_path: str,
        model_path: Path,
        prompt: str,
        max_tokens: int,
        temperature: float,
        threads: int,
        timeout: int,
    ) -> LLMResponse:
        start = time.monotonic()
        cmd = [
            cli_path,
            "-m",
            str(model_path),
            "-ngl",
            "0",
            "-c",
            str(self.settings.arc_llm_n_ctx),
            "-t",
            str(threads),
            "-n",
            str(max_tokens),
            "--temp",
            str(temperature),
            "--no-display-prompt",
            "-p",
            prompt,
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                timeout=timeout,
                check=False,
            )
            elapsed = int((time.monotonic() - start) * 1000)
            if proc.returncode != 0:
                err = (proc.stderr or proc.stdout or "").strip()[-400:]
                return LLMResponse(
                    ok=False,
                    backend="cli",
                    model_path=str(model_path),
                    elapsed_ms=elapsed,
                    error=f"llama-cli exited with code {proc.returncode}: {err}",
                )
            return LLMResponse(
                ok=True,
                text=proc.stdout.strip(),
                backend="cli",
                model_path=str(model_path),
                elapsed_ms=elapsed,
            )
        except subprocess.TimeoutExpired:
            elapsed = int((time.monotonic() - start) * 1000)
            return LLMResponse(
                ok=False,
                backend="cli",
                model_path=str(model_path),
                elapsed_ms=elapsed,
                error=f"Inference timed out after {timeout}s.",
            )
        except Exception as exc:
            elapsed = int((time.monotonic() - start) * 1000)
            return LLMResponse(
                ok=False,
                backend="cli",
                model_path=str(model_path),
                elapsed_ms=elapsed,
                error=str(exc),
            )

    def _generate_python(
        self,
        model_path: Path,
        prompt: str,
        max_tokens: int,
        temperature: float,
        threads: int,
    ) -> LLMResponse:
        from llama_cpp import Llama

        start = time.monotonic()
        try:
            if self._model is None or self._loaded_path != str(model_path):
                self.unload()
                self._model = Llama(
                    model_path=str(model_path),
                    n_ctx=self.settings.arc_llm_n_ctx,
                    n_threads=threads,
                    n_gpu_layers=0,
                    verbose=False,
                )
                self._loaded_path = str(model_path)

            output = self._model(
                prompt,
                max_tokens=max_tokens,
                temperature=temperature,
                stop=["<|im_end|>", "</s>"],
                echo=False,
            )
            text = output["choices"][0]["text"].strip()
            elapsed = int((time.monotonic() - start) * 1000)
            return LLMResponse(
                ok=True,
                text=text,
                backend="python",
                model_path=str(model_path),
                elapsed_ms=elapsed,
            )
        except Exception as exc:
            elapsed = int((time.monotonic() - start) * 1000)
            logger.warning("llama-cpp-python inference failed: %s", exc)
            return LLMResponse(
                ok=False,
                backend="python",
                model_path=str(model_path),
                elapsed_ms=elapsed,
                error=str(exc),
            )
        finally:
            if self.settings.arc_llm_unload_after_use:
                self.unload()

    def generate_json(
        self,
        prompt: str,
        *,
        max_tokens: int | None = None,
        timeout_sec: int | None = None,
    ) -> tuple[dict[str, Any] | None, LLMResponse]:
        """Run inference and parse a JSON object from the output."""
        resp = self.generate(
            prompt, max_tokens=max_tokens, temperature=0.1, timeout_sec=timeout_sec
        )
        if not resp.ok:
            return None, resp
        parsed = extract_json_object(resp.text)
        if parsed is None:
            resp.error = "Model output could not be parsed as valid JSON."
        return parsed, resp

    def smoke_test(self) -> LLMResponse:
        """Execute a real small CPU-only inference test."""
        return self.generate(
            "Reply with the exact word OK and nothing else.\nAnswer:",
            max_tokens=16,
            temperature=0.0,
            timeout_sec=min(45, self.settings.arc_llm_timeout_sec),
        )


def extract_json_object(text: str) -> dict[str, Any] | None:
    """Extract the first valid JSON object from model output."""
    if not text:
        return None
    cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", text.strip(), flags=re.I | re.M)
    try:
        obj = json.loads(cleaned)
        if isinstance(obj, dict):
            return obj
    except json.JSONDecodeError:
        pass

    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            obj = json.loads(cleaned[start : end + 1])
            if isinstance(obj, dict):
                return obj
        except json.JSONDecodeError:
            return None
    return None
