"""OCR engines behind one small interface, so they can be swapped and benchmarked."""

import os
import shutil
import tempfile
from pathlib import Path
from typing import Protocol

from PIL import Image, ImageOps


class OcrEngine(Protocol):
    name: str

    def is_available(self) -> bool: ...

    def ocr(self, image: Image.Image) -> str: ...


class OcrUnavailable(RuntimeError):
    """Raised when a scan needs OCR but no engine is installed."""


def prepare_for_ocr(image: Image.Image) -> Image.Image:
    """Greyscale and auto-contrast: cheap steps that help Tesseract on phone photos."""
    image = ImageOps.exif_transpose(image)
    return ImageOps.autocontrast(image.convert("L"), cutoff=1)


class TesseractEngine:
    name = "tesseract"

    def __init__(self, tesseract_cmd: str = "", lang: str = "eng") -> None:
        import pytesseract

        self._pt = pytesseract
        if tesseract_cmd:
            pytesseract.pytesseract.tesseract_cmd = tesseract_cmd
        self.lang = lang

    def is_available(self) -> bool:
        cmd = self._pt.pytesseract.tesseract_cmd
        if not shutil.which(cmd):
            return False
        try:
            self._pt.get_tesseract_version()
        except (self._pt.TesseractNotFoundError, OSError):
            return False
        return True

    def ocr(self, image: Image.Image) -> str:
        # psm 6: treat the page as one uniform block of text, which keeps table rows together.
        return self._pt.image_to_string(prepare_for_ocr(image), lang=self.lang, config="--psm 6")


class OcriaNanoEngine:
    """LlamaIndex OCRia-nano-1 via LiteParse. Its licence restricts commercial use (see README)."""

    name = "ocria-nano"

    def __init__(self, model_dir: str = "") -> None:
        if model_dir:
            os.environ["LITEPARSE_MODEL_DIR"] = model_dir
        self._parser = None

    def is_available(self) -> bool:
        try:
            import liteparse  # noqa: F401
        except ImportError:
            return False
        # LiteParse's own default when LITEPARSE_MODEL_DIR is not set.
        default = Path(os.environ.get("LOCALAPPDATA", Path.home() / ".cache")) / "liteparse" / "models"
        model_root = Path(os.environ.get("LITEPARSE_MODEL_DIR") or default)
        return (model_root / "ocria-nano" / "manifest.json").exists()

    def ocr(self, image: Image.Image) -> str:
        if self._parser is None:
            from liteparse import LiteParse

            self._parser = LiteParse(ocr_backend="ocria-nano", quiet=True)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "page.png"
            ImageOps.exif_transpose(image).convert("RGB").save(path)
            return self._parser.parse(str(path)).text


def build_ocr_engine(engine: str, tesseract_cmd: str = "", model_dir: str = "") -> OcrEngine:
    """engine: auto (OCRia-nano if its model is installed, else Tesseract), ocria-nano or tesseract."""
    if engine == "auto":
        ocria = OcriaNanoEngine(model_dir)
        return ocria if ocria.is_available() else TesseractEngine(tesseract_cmd)
    if engine == "ocria-nano":
        return OcriaNanoEngine(model_dir)
    if engine == "tesseract":
        return TesseractEngine(tesseract_cmd)
    raise ValueError(f"Unknown OCR_ENGINE {engine!r}: use auto, ocria-nano or tesseract")
