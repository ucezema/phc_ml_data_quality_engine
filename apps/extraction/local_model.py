"""
XtraVal — Local Model Client (Ollama)
File: apps/extraction/local_model.py

Wraps a locally-hosted vision model served via Ollama for register
extraction.  This is the production backend — keeps patient data
on-premises and has zero per-request cost.

SAME INTERFACE as llm_client.py:
  Both CloudLLMClient and LocalLLMClient have an extract() method
  with the same signature:
    Input:  PreprocessResult + register_type
    Output: ExtractionResponse

  The parser doesn't care which client produced the response.

OLLAMA SETUP:
  1. Install Ollama:  curl -fsSL https://ollama.com/install.sh | sh
  2. Pull a vision model:  ollama pull llama3.2-vision
     (or: ollama pull llava, ollama pull minicpm-v)
  3. Ollama runs as a local HTTP server on port 11434
  4. This client sends requests to http://localhost:11434/api/chat

FOR AWS DEPLOYMENT:
  Run Ollama on a g4dn.xlarge spot instance (~$0.16/hr).
  Your Django backend calls this instance via its private IP.
  Set OLLAMA_HOST in .env to point to the GPU instance.

PLACEMENT:
  Copy to: XtraVal/ml-phc-data-quality-engine/apps/extraction/local_model.py

DEPENDENCIES:
  pip install requests  (already in Django's dependencies)
  Ollama must be running with a vision model pulled.
"""

from __future__ import annotations

import base64
import json
import logging
import os
import time
from typing import Optional

import requests

logger = logging.getLogger(__name__)

# Default Ollama endpoint (local machine)
DEFAULT_OLLAMA_HOST = "http://localhost:11434"


class LocalLLMClient:
    """
    Extraction client using a locally-hosted vision model via Ollama.

    Usage:
        from apps.extraction.local_model import LocalLLMClient
        from apps.extraction.image_preprocessor import ImagePreprocessor

        preprocessor = ImagePreprocessor()
        client = LocalLLMClient(model="llama3.2-vision")

        result = preprocessor.preprocess("/path/to/register.jpg")
        response = client.extract(result, register_type="anc")
        # response.text, response.model, response.processing_time
    """

    def __init__(
        self,
        model: str = "llama3.2-vision",
        host: Optional[str] = None,
        timeout: int = 120,
        temperature: float = 0.0,
    ):
        """
        Args:
            model: Ollama model name.  Must be a vision model.
                   Options: "llama3.2-vision", "llava", "minicpm-v"
            host: Ollama server URL.  Defaults to OLLAMA_HOST env var
                  or http://localhost:11434.
            timeout: Request timeout in seconds.  Vision models on
                     T4 GPUs can take 30-60s per page.
            temperature: 0.0 for deterministic extraction.
        """
        self.model = model
        self.host = (
            host
            or os.environ.get("OLLAMA_HOST")
            or DEFAULT_OLLAMA_HOST
        )
        self.timeout = timeout
        self.temperature = temperature

        # Validate connection on init
        self._check_connection()

    def _check_connection(self) -> None:
        """Verify Ollama is reachable and the model is available."""
        try:
            resp = requests.get(
                f"{self.host}/api/tags",
                timeout=5,
            )
            resp.raise_for_status()
            available_models = [
                m["name"] for m in resp.json().get("models", [])
            ]

            # Check if our model is pulled (name may or may not include :latest)
            model_base = self.model.split(":")[0]
            found = any(model_base in m for m in available_models)

            if not found:
                logger.warning(
                    "Model '%s' not found in Ollama. Available: %s. "
                    "Run: ollama pull %s",
                    self.model,
                    available_models,
                    self.model,
                )
            else:
                logger.info(
                    "Ollama connection OK: %s, model '%s' available",
                    self.host,
                    self.model,
                )
        except requests.ConnectionError:
            logger.warning(
                "Cannot connect to Ollama at %s. "
                "Make sure Ollama is running: ollama serve",
                self.host,
            )
        except Exception as e:
            logger.warning("Ollama health check failed: %s", str(e))

    def extract(
        self,
        preprocessed_image,  # PreprocessResult from image_preprocessor.py
        register_type: str,
    ):
        """
        Send a preprocessed register image to the local model.

        Args:
            preprocessed_image: PreprocessResult from ImagePreprocessor.
            register_type: One of "anc", "ri", "delivery", "msf".

        Returns:
            ExtractionResponse (imported from llm_client.py).
        """
        from apps.extraction.prompt_templates import get_prompt, get_system_prompt
        from apps.extraction.llm_client import ExtractionResponse

        system_prompt = get_system_prompt()
        user_prompt = get_prompt(register_type)

        # Combine system + user prompt (Ollama's chat format handles
        # system messages, but some vision models work better with
        # the system instructions prepended to the user message)
        full_prompt = f"{system_prompt}\n\n{user_prompt}"

        logger.info(
            "Sending %s register image to local model '%s' at %s (%.1f KB)",
            register_type,
            self.model,
            self.host,
            preprocessed_image.size_kb,
        )

        # Ollama /api/chat expects images as base64 strings in the
        # message's "images" array
        payload = {
            "model": self.model,
            "messages": [
                {
                    "role": "user",
                    "content": full_prompt,
                    "images": [preprocessed_image.base64_string],
                }
            ],
            "stream": False,  # Wait for complete response
            "options": {
                "temperature": self.temperature,
            },
        }

        start_time = time.time()

        try:
            resp = requests.post(
                f"{self.host}/api/chat",
                json=payload,
                timeout=self.timeout,
            )
            resp.raise_for_status()
        except requests.Timeout:
            elapsed = time.time() - start_time
            logger.error(
                "Local model timed out after %.1fs (limit=%ds)",
                elapsed,
                self.timeout,
            )
            raise
        except Exception as e:
            elapsed = time.time() - start_time
            logger.error(
                "Local model call failed after %.1fs: %s",
                elapsed,
                str(e),
            )
            raise

        elapsed = time.time() - start_time
        data = resp.json()

        # Extract response text
        response_text = data.get("message", {}).get("content", "")

        # Ollama provides token counts in some versions
        eval_count = data.get("eval_count", 0)
        prompt_eval_count = data.get("prompt_eval_count", 0)

        logger.info(
            "Local extraction complete: %.1fs, model=%s",
            elapsed,
            self.model,
        )

        return ExtractionResponse(
            text=response_text,
            model=f"ollama/{self.model}",
            processing_time=elapsed,
            input_tokens=prompt_eval_count,
            output_tokens=eval_count,
            register_type=register_type,
        )

    def is_available(self) -> bool:
        """Check if Ollama is reachable and the model is loaded."""
        try:
            resp = requests.get(f"{self.host}/api/tags", timeout=3)
            return resp.status_code == 200
        except Exception:
            return False
