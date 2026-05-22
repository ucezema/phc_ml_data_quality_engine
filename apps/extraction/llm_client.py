"""
XtraVal — LLM Client (Cloud API)
File: apps/extraction/llm_client.py

Wraps the Anthropic Claude API for vision-based register extraction.
This is the MVP extraction backend — send a preprocessed register
image + prompt, get back JSON with extracted records.

DESIGN:
  The extract() method follows a simple contract:
    Input:  preprocessed image (PreprocessResult) + register_type string
    Output: raw LLM response text (should be JSON)

  This same contract is implemented by local_model.py for the local SLM.
  The rest of the pipeline (parser.py) doesn't care which backend produced
  the response — it just validates the JSON against Pydantic schemas.

SWITCHING BETWEEN PROVIDERS:
  The pipeline will call whichever client you configure:
    client = CloudLLMClient()          # Claude API
    client = LocalLLMClient()          # Ollama local model
  Both have the same extract() signature.

API KEY:
  Store your Anthropic API key in .env as ANTHROPIC_API_KEY.
  NEVER hardcode it.  The client reads it from the environment.

PLACEMENT:
  Copy to: XtraVal/ml-phc-data-quality-engine/apps/extraction/llm_client.py

DEPENDENCIES:
  pip install anthropic>=0.25
"""

from __future__ import annotations

import logging
import os
import time
from typing import Optional

logger = logging.getLogger(__name__)


class CloudLLMClient:
    """
    Extraction client using the Anthropic Claude API (vision).

    Usage:
        from apps.extraction.llm_client import CloudLLMClient
        from apps.extraction.image_preprocessor import ImagePreprocessor

        preprocessor = ImagePreprocessor()
        client = CloudLLMClient()

        result = preprocessor.preprocess("/path/to/register.jpg")
        response = client.extract(result, register_type="anc")
        # response.text contains the JSON string
        # response.model contains the model name
        # response.processing_time contains elapsed seconds
    """

    def __init__(
        self,
        model: str = "claude-sonnet-4-20250514",
        max_tokens: int = 4096,
        temperature: float = 0.0,
        api_key: Optional[str] = None,
    ):
        """
        Args:
            model: Anthropic model identifier. Sonnet is the best
                   balance of cost and accuracy for structured extraction.
            max_tokens: Maximum tokens in the response. 4096 is enough
                        for ~30-40 register rows per page.
            temperature: 0.0 for deterministic extraction (we want
                         consistency, not creativity).
            api_key: Anthropic API key. If None, reads from
                     ANTHROPIC_API_KEY environment variable.
        """
        self.model = model
        self.max_tokens = max_tokens
        self.temperature = temperature

        # Resolve API key
        self._api_key = api_key or os.environ.get("ANTHROPIC_API_KEY")
        if not self._api_key:
            raise ValueError(
                "Anthropic API key not found. Set ANTHROPIC_API_KEY in your "
                ".env file or pass api_key= to CloudLLMClient()."
            )

        # Import anthropic here so the module can be imported even
        # without the anthropic package installed (useful for testing)
        try:
            import anthropic
            self._client = anthropic.Anthropic(api_key=self._api_key)
        except ImportError:
            raise ImportError(
                "The 'anthropic' package is required for CloudLLMClient. "
                "Install it with: pip install anthropic"
            )

    def extract(
        self,
        preprocessed_image,  # PreprocessResult from image_preprocessor.py
        register_type: str,
    ) -> ExtractionResponse:
        """
        Send a preprocessed register image to Claude for extraction.

        Args:
            preprocessed_image: PreprocessResult from ImagePreprocessor.
                                Must have .base64_string and .media_type.
            register_type: One of "anc", "ri", "delivery", "msf".

        Returns:
            ExtractionResponse with the raw text, model name, and timing.

        Raises:
            ValueError: If register_type is invalid.
            anthropic.APIError: If the API call fails.
        """
        # Import prompt templates
        from apps.extraction.prompt_templates import get_prompt, get_system_prompt

        system_prompt = get_system_prompt()
        user_prompt = get_prompt(register_type)

        logger.info(
            "Sending %s register image to %s (%.1f KB)",
            register_type,
            self.model,
            preprocessed_image.size_kb,
        )

        # Build the message with image + text
        # The image goes as a content block alongside the text prompt
        message_content = [
            # Image block — the register photograph
            preprocessed_image.api_payload,
            # Text block — the extraction instructions
            {
                "type": "text",
                "text": user_prompt,
            },
        ]

        start_time = time.time()

        try:
            response = self._client.messages.create(
                model=self.model,
                max_tokens=self.max_tokens,
                temperature=self.temperature,
                system=system_prompt,
                messages=[
                    {
                        "role": "user",
                        "content": message_content,
                    }
                ],
            )
        except Exception as e:
            elapsed = time.time() - start_time
            logger.error(
                "API call failed after %.1fs: %s", elapsed, str(e)
            )
            raise

        elapsed = time.time() - start_time

        # Extract the text content from the response
        # Claude returns a list of content blocks; we want the text one
        response_text = ""
        for block in response.content:
            if block.type == "text":
                response_text += block.text

        # Log usage stats
        input_tokens = response.usage.input_tokens if response.usage else 0
        output_tokens = response.usage.output_tokens if response.usage else 0

        logger.info(
            "Extraction complete: %.1fs, %d input tokens, %d output tokens",
            elapsed,
            input_tokens,
            output_tokens,
        )

        return ExtractionResponse(
            text=response_text,
            model=self.model,
            processing_time=elapsed,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            register_type=register_type,
        )


# ════════════════════════════════════════════════════════════════
# RESPONSE CONTAINER
# ════════════════════════════════════════════════════════════════

class ExtractionResponse:
    """
    Holds the raw LLM response plus metadata.

    This is the same class used by both CloudLLMClient and
    LocalLLMClient — the parser doesn't care which produced it.
    """

    def __init__(
        self,
        text: str,
        model: str,
        processing_time: float,
        input_tokens: int = 0,
        output_tokens: int = 0,
        register_type: str = "",
    ):
        self.text = text
        self.model = model
        self.processing_time = processing_time
        self.input_tokens = input_tokens
        self.output_tokens = output_tokens
        self.register_type = register_type

    def __repr__(self) -> str:
        return (
            f"ExtractionResponse(model={self.model}, "
            f"{len(self.text)} chars, "
            f"{self.processing_time:.1f}s)"
        )

    @property
    def estimated_cost_usd(self) -> float:
        """
        Rough cost estimate for Claude Sonnet.
        Pricing as of early 2026 (check docs.anthropic.com for current):
          Input:  $3.00 per 1M tokens
          Output: $15.00 per 1M tokens
        Image tokens vary by size but are typically 1000-3000 tokens.
        """
        input_cost = (self.input_tokens / 1_000_000) * 3.00
        output_cost = (self.output_tokens / 1_000_000) * 15.00
        return input_cost + output_cost
