"""
XtraVal — Image Preprocessor
File: apps/extraction/image_preprocessor.py

Prepares register photographs for LLM extraction.  Raw photos from
supervisors' phones may be too large, poorly lit, low contrast, or
noisy.  This module cleans them up to maximize extraction accuracy.

PREPROCESSING PIPELINE (in order):
  1. Load image from file path, S3 bytes, or raw bytes
  2. Resize — keep within API size limits (≤5MB for Claude) and reduce
     cost (API pricing is partly based on image token count)
  3. CLAHE — Contrast Limited Adaptive Histogram Equalization enhances
     faded ink against paper background
  4. Denoise (optional) — reduces grain from low-light phone cameras
  5. Encode — return as JPEG bytes + base64 string ready for API call

WHY NOT GRAYSCALE?
  Testing will determine whether color or grayscale works better.
  Color preserves ink color differences (blue pen vs. black pen vs.
  red stamps) which may help the LLM distinguish columns.  We default
  to color and provide a grayscale option.

PLACEMENT:
  Copy to: XtraVal/ml-phc-data-quality-engine/apps/extraction/image_preprocessor.py

DEPENDENCIES:
  pip install opencv-python>=4.8 Pillow>=10.0
"""

from __future__ import annotations

import base64
import io
import logging
from pathlib import Path
from typing import Optional

import cv2
import numpy as np
from PIL import Image

logger = logging.getLogger(__name__)


# ════════════════════════════════════════════════════════════════
# CONFIGURATION DEFAULTS
# ════════════════════════════════════════════════════════════════
# These can be overridden per-call.  The defaults are tuned for
# typical Nigerian PHC register photos taken on mid-range Android
# phones (8–12MP cameras, variable lighting).

DEFAULT_MAX_DIMENSION = 2048       # pixels — longest side
DEFAULT_MAX_FILE_SIZE = 4_500_000  # bytes (~4.5MB, safe under 5MB API limit)
DEFAULT_JPEG_QUALITY = 85          # JPEG compression quality (0–100)
DEFAULT_CLAHE_CLIP = 1.5           # CLAHE clip limit (higher = more contrast)
DEFAULT_CLAHE_GRID = (8, 8)        # CLAHE tile grid size


class ImagePreprocessor:
    """
    Cleans up register photographs for LLM extraction.

    Usage:
        preprocessor = ImagePreprocessor()

        # From a file path:
        result = preprocessor.preprocess("/path/to/register_photo.jpg")

        # From raw bytes (e.g., downloaded from S3):
        result = preprocessor.preprocess_bytes(s3_image_bytes)

        # Result contains:
        result.image_bytes    # JPEG bytes ready for API
        result.base64_string  # base64-encoded string for API payload
        result.width          # final width in pixels
        result.height         # final height in pixels
        result.file_size      # final size in bytes
        result.was_resized    # whether resizing was applied
        result.was_enhanced   # whether CLAHE was applied
    """

    def __init__(
        self,
        max_dimension: int = DEFAULT_MAX_DIMENSION,
        max_file_size: int = DEFAULT_MAX_FILE_SIZE,
        jpeg_quality: int = DEFAULT_JPEG_QUALITY,
        clahe_clip: float = DEFAULT_CLAHE_CLIP,
        clahe_grid: tuple[int, int] = DEFAULT_CLAHE_GRID,
        apply_clahe: bool = True,
        apply_denoise: bool = False,
        convert_grayscale: bool = False,
    ):
        """
        Args:
            max_dimension: Maximum pixels for the longest side.
            max_file_size: Maximum output file size in bytes.
            jpeg_quality: JPEG compression quality (0-100).
            clahe_clip: CLAHE contrast clip limit. Higher = more contrast.
            clahe_grid: CLAHE tile grid size. (8,8) works well for registers.
            apply_clahe: Whether to apply CLAHE contrast enhancement.
            apply_denoise: Whether to apply denoising (slower, helps in low light).
            convert_grayscale: Whether to convert to grayscale before sending.
        """
        self.max_dimension = max_dimension
        self.max_file_size = max_file_size
        self.jpeg_quality = jpeg_quality
        self.clahe_clip = clahe_clip
        self.clahe_grid = clahe_grid
        self.apply_clahe = apply_clahe
        self.apply_denoise = apply_denoise
        self.convert_grayscale = convert_grayscale

    # ────────────────────────────────────────────────────────────
    # PUBLIC METHODS
    # ────────────────────────────────────────────────────────────

    def preprocess(self, image_path: str | Path) -> PreprocessResult:
        """
        Preprocess a register image from a file path.

        Args:
            image_path: Path to the image file (JPEG, PNG, etc.)

        Returns:
            PreprocessResult with cleaned image bytes and metadata.

        Raises:
            FileNotFoundError: If the image file doesn't exist.
            ValueError: If the file can't be read as an image.
        """
        path = Path(image_path)
        if not path.exists():
            raise FileNotFoundError(f"Image not found: {path}")

        # Read file as bytes
        raw_bytes = path.read_bytes()
        logger.info(
            "Loading image: %s (%.1f KB)",
            path.name,
            len(raw_bytes) / 1024,
        )

        return self._process(raw_bytes, source_name=path.name)

    def preprocess_bytes(
        self,
        image_bytes: bytes,
        source_name: str = "unknown",
    ) -> PreprocessResult:
        """
        Preprocess a register image from raw bytes.
        Use this when loading from S3 or any in-memory source.

        Args:
            image_bytes: Raw image file bytes.
            source_name: Descriptive name for logging.

        Returns:
            PreprocessResult with cleaned image bytes and metadata.
        """
        logger.info(
            "Processing image from bytes: %s (%.1f KB)",
            source_name,
            len(image_bytes) / 1024,
        )
        return self._process(image_bytes, source_name=source_name)

    # ────────────────────────────────────────────────────────────
    # INTERNAL PIPELINE
    # ────────────────────────────────────────────────────────────

    def _process(self, raw_bytes: bytes, source_name: str) -> PreprocessResult:
        """Run the full preprocessing pipeline."""

        # Step 1: Decode bytes → OpenCV numpy array (BGR format)
        img = self._decode_image(raw_bytes)
        original_h, original_w = img.shape[:2]
        was_resized = False
        was_enhanced = False

        logger.info(
            "Original dimensions: %dx%d",
            original_w,
            original_h,
        )

        # Step 1.5: Auto-rotate if needed
        img, was_rotated = self._auto_rotate(img)


        # Step 2: Resize if needed
        img, was_resized = self._resize(img)

        # Step 3: Convert to grayscale if requested
        if self.convert_grayscale and len(img.shape) == 3:
            img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
            logger.info("Converted to grayscale")

        # Step 4: Apply CLAHE contrast enhancement
        if self.apply_clahe:
            img = self._apply_clahe(img)
            was_enhanced = True

        # Step 5: Apply denoising if requested
        if self.apply_denoise:
            img = self._apply_denoise(img)
            logger.info("Applied denoising")

        # Step 6: Encode to JPEG bytes
        image_bytes = self._encode_jpeg(img)

        # Step 7: If still too large, reduce quality iteratively
        quality = self.jpeg_quality
        while len(image_bytes) > self.max_file_size and quality > 30:
            quality -= 10
            logger.info(
                "Image too large (%.1f KB), reducing JPEG quality to %d",
                len(image_bytes) / 1024,
                quality,
            )
            image_bytes = self._encode_jpeg(img, quality=quality)

        # Get final dimensions
        final_h, final_w = img.shape[:2]

        # Build base64 string for API payload
        b64_string = base64.standard_b64encode(image_bytes).decode("utf-8")

        logger.info(
            "Preprocessing complete: %dx%d, %.1f KB, resized=%s, enhanced=%s",
            final_w,
            final_h,
            len(image_bytes) / 1024,
            was_resized,
            was_enhanced,
        )

        return PreprocessResult(
            image_bytes=image_bytes,
            base64_string=b64_string,
            width=final_w,
            height=final_h,
            file_size=len(image_bytes),
            original_width=original_w,
            original_height=original_h,
            was_resized=was_resized,
            was_enhanced=was_enhanced,
            source_name=source_name,
        )

    def _decode_image(self, raw_bytes: bytes) -> np.ndarray:
        """Decode raw bytes into an OpenCV image array."""
        # Convert bytes to numpy array, then decode
        arr = np.frombuffer(raw_bytes, dtype=np.uint8)
        img = cv2.imdecode(arr, cv2.IMREAD_COLOR)

        if img is None:
            raise ValueError(
                "Could not decode image. File may be corrupted or "
                "in an unsupported format."
            )
        return img
    
    
    def _auto_rotate(self, img: np.ndarray) -> tuple[np.ndarray, bool]:
        '''
        Detect and correct image orientation using EXIF data
        and text orientation heuristics.
        
        Many phone cameras embed EXIF orientation tags. OpenCV
        ignores these, so images can appear sideways or upside-down.
        We also do a simple text-line detection: if most detected
        lines are vertical instead of horizontal, the image is 
        likely rotated 90°.
        '''
        rotated = False
        
        # Method 1: Try EXIF orientation via Pillow
        try:
            from PIL import Image as PILImage
            import io
            
            # Re-encode the OpenCV image to bytes, then read with Pillow
            _, buf = cv2.imencode('.jpg', img)
            pil_img = PILImage.open(io.BytesIO(buf.tobytes()))
            
            exif = pil_img.getexif()
            orientation = exif.get(274)  # 274 = Orientation tag
            
            if orientation == 3:  # 180 degrees
                img = cv2.rotate(img, cv2.ROTATE_180)
                rotated = True
                logger.info("Auto-rotated 180° (EXIF)")
            elif orientation == 6:  # 90 CW
                img = cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
                rotated = True
                logger.info("Auto-rotated 90° CW (EXIF)")
            elif orientation == 8:  # 90 CCW
                img = cv2.rotate(img, cv2.ROTATE_90_COUNTERCLOCKWISE)
                rotated = True
                logger.info("Auto-rotated 90° CCW (EXIF)")
        except Exception as e:
            logger.debug("EXIF rotation check failed: %s", e)
        
        # Method 2: If no EXIF, try text orientation detection
        # Convert to grayscale for edge detection
        if not rotated:
            try:
                gray = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY) if len(img.shape) == 3 else img
                edges = cv2.Canny(gray, 50, 150, apertureSize=3)
                lines = cv2.HoughLinesP(edges, 1, np.pi/180, 100,
                                        minLineLength=100, maxLineGap=10)
                if lines is not None and len(lines) > 5:
                    angles = []
                    for line in lines:
                        x1, y1, x2, y2 = line[0]
                        angle = np.degrees(np.arctan2(y2 - y1, x2 - x1))
                        angles.append(angle)
                    
                    # If most lines are near-vertical (±20° from 90°),
                    # the image is probably rotated 90°
                    vertical_count = sum(1 for a in angles if 70 < abs(a) < 110)
                    horizontal_count = sum(1 for a in angles if abs(a) < 20 or abs(a) > 160)
                    
                    if vertical_count > horizontal_count * 2:
                        img = cv2.rotate(img, cv2.ROTATE_90_CLOCKWISE)
                        rotated = True
                        logger.info("Auto-rotated 90° CW (line detection)")
            except Exception as e:
                logger.debug("Line-based rotation detection failed: %s", e)
        
        return img, rotated

    def _resize(self, img: np.ndarray) -> tuple[np.ndarray, bool]:
        """
        Resize image so longest side ≤ max_dimension.
        Maintains aspect ratio.  Uses INTER_AREA for downscaling
        (best quality for register text).
        """
        h, w = img.shape[:2]
        longest = max(h, w)

        if longest <= self.max_dimension:
            return img, False

        # Calculate scale factor
        scale = self.max_dimension / longest
        new_w = int(w * scale)
        new_h = int(h * scale)

        # INTER_AREA is best for shrinking — preserves text clarity
        resized = cv2.resize(img, (new_w, new_h), interpolation=cv2.INTER_AREA)
        logger.info(
            "Resized: %dx%d → %dx%d (scale=%.2f)",
            w, h, new_w, new_h, scale,
        )
        return resized, True

    def _apply_clahe(self, img: np.ndarray) -> np.ndarray:
        """
        Apply CLAHE (Contrast Limited Adaptive Histogram Equalization).

        CLAHE works by dividing the image into small tiles, computing
        a histogram equalization for each tile, and then stitching them
        together with interpolation.  The "clip limit" prevents
        over-amplification of noise.

        For register photos, this makes faded blue/black ink stand out
        more clearly against yellowed or dirty paper.

        Works on both color (BGR) and grayscale images.
        """
        clahe = cv2.createCLAHE(
            clipLimit=self.clahe_clip,
            tileGridSize=self.clahe_grid,
        )

        if len(img.shape) == 2:
            # Grayscale — apply directly
            result = clahe.apply(img)
        else:
            # Color — convert to LAB color space, apply CLAHE to the
            # L (lightness) channel only, then convert back.
            # This enhances contrast without distorting colors.
            lab = cv2.cvtColor(img, cv2.COLOR_BGR2LAB)
            l_channel, a_channel, b_channel = cv2.split(lab)
            l_enhanced = clahe.apply(l_channel)
            lab_enhanced = cv2.merge([l_enhanced, a_channel, b_channel])
            result = cv2.cvtColor(lab_enhanced, cv2.COLOR_LAB2BGR)

        logger.info(
            "Applied CLAHE (clip=%.1f, grid=%s)",
            self.clahe_clip,
            self.clahe_grid,
        )
        return result

    def _apply_denoise(self, img: np.ndarray) -> np.ndarray:
        """
        Apply non-local means denoising.
        This is slower but helpful for photos taken in low light
        with high ISO (grainy images).
        """
        if len(img.shape) == 2:
            # Grayscale
            return cv2.fastNlMeansDenoising(img, None, h=10)
        else:
            # Color
            return cv2.fastNlMeansDenoisingColored(img, None, h=10, hForColorComponents=10)

    def _encode_jpeg(
        self,
        img: np.ndarray,
        quality: Optional[int] = None,
    ) -> bytes:
        """Encode OpenCV image to JPEG bytes."""
        q = quality if quality is not None else self.jpeg_quality
        encode_params = [cv2.IMWRITE_JPEG_QUALITY, q]
        success, encoded = cv2.imencode(".jpg", img, encode_params)
        if not success:
            raise ValueError("Failed to encode image as JPEG")
        return encoded.tobytes()


# ════════════════════════════════════════════════════════════════
# RESULT CONTAINER
# ════════════════════════════════════════════════════════════════

class PreprocessResult:
    """
    Holds the output of preprocessing — the cleaned image plus
    metadata about what was done.

    Attributes:
        image_bytes: JPEG-encoded image bytes (send this to the LLM API).
        base64_string: Base64-encoded string (used in API JSON payload).
        width: Final image width in pixels.
        height: Final image height in pixels.
        file_size: Final file size in bytes.
        original_width: Width before preprocessing.
        original_height: Height before preprocessing.
        was_resized: Whether the image was resized.
        was_enhanced: Whether CLAHE was applied.
        source_name: Name of the source file (for logging).
        media_type: MIME type — always "image/jpeg" after preprocessing.
    """

    def __init__(
        self,
        image_bytes: bytes,
        base64_string: str,
        width: int,
        height: int,
        file_size: int,
        original_width: int,
        original_height: int,
        was_resized: bool,
        was_enhanced: bool,
        source_name: str,
    ):
        self.image_bytes = image_bytes
        self.base64_string = base64_string
        self.width = width
        self.height = height
        self.file_size = file_size
        self.original_width = original_width
        self.original_height = original_height
        self.was_resized = was_resized
        self.was_enhanced = was_enhanced
        self.source_name = source_name
        self.media_type = "image/jpeg"

    def __repr__(self) -> str:
        return (
            f"PreprocessResult("
            f"{self.width}x{self.height}, "
            f"{self.file_size / 1024:.1f}KB, "
            f"resized={self.was_resized}, "
            f"enhanced={self.was_enhanced})"
        )

    @property
    def size_kb(self) -> float:
        """File size in kilobytes."""
        return self.file_size / 1024

    @property
    def size_mb(self) -> float:
        """File size in megabytes."""
        return self.file_size / (1024 * 1024)

    @property
    def api_payload(self) -> dict:
        """
        Returns a dict ready to drop into the Anthropic API
        message content block:

            {
                "type": "image",
                "source": {
                    "type": "base64",
                    "media_type": "image/jpeg",
                    "data": "<base64 string>"
                }
            }
        """
        return {
            "type": "image",
            "source": {
                "type": "base64",
                "media_type": self.media_type,
                "data": self.base64_string,
            },
        }
