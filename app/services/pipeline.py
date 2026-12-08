"""How one document becomes fields: local first, paid reader only when in doubt.

EXTRACTOR: auto (local, Sarvam for doubtful documents), local (never paid),
sarvam (Sarvam for every document) or claude (Claude instead of rules on local text).
"""

import logging
from dataclasses import dataclass, field

import requests

from app.services.extraction import (
    Extraction,
    ExtractionError,
    Extractor,
    LlmExtractor,
    FallbackExtractor,
    RuleExtractor,
)
from app.services.ocr import OcrEngine, OcrUnavailable
from app.services.reader import read_document
from app.services.sarvam import SarvamExtractor
from app.services.selfcheck import doubts

log = logging.getLogger(__name__)

MODES = {"auto", "local", "sarvam", "claude"}


@dataclass
class ReadOutcome:
    """What reading and extraction produced for one file."""

    text: str | None = None
    source: str | None = None  # "pdf_text", "ocr" or "sarvam"
    page_count: int | None = None
    extraction: Extraction | None = None
    confidence: dict[str, float] = field(default_factory=dict)
    doubts: list[str] = field(default_factory=list)  # why the local result was sent on, if it was
    error: str | None = None


@dataclass
class Pipeline:
    ocr: OcrEngine | None
    text_extractor: Extractor
    sarvam: SarvamExtractor | None = None
    sarvam_first: bool = False

    @property
    def description(self) -> str:
        ocr = self.ocr.name if self.ocr and self.ocr.is_available() else "no OCR"
        local = f"local ({ocr} + {getattr(self.text_extractor, 'method', 'rules')})"
        if self.sarvam_first:
            return f"Sarvam first, {local} if it fails"
        if self.sarvam:
            return f"{local}, Sarvam for doubtful documents"
        return f"{local} only"

    def run(self, filename: str, data: bytes, mime: str) -> ReadOutcome:
        """Read one file and extract its fields."""
        if self.sarvam_first:
            outcome = self._try_sarvam(filename, data, mime)
            return outcome if outcome.extraction else self._local(filename, data, mime)

        outcome = self._local(filename, data, mime)
        reasons = doubts(outcome.extraction.fields) if outcome.extraction else ["the document could not be read"]
        if not reasons or self.sarvam is None:
            return outcome

        log.info("Local result for %s is doubtful (%s); asking Sarvam", filename, "; ".join(reasons))
        paid = self._try_sarvam(filename, data, mime)
        if paid.extraction is None:
            outcome.doubts = reasons
            return outcome
        paid.text, paid.page_count, paid.doubts = outcome.text, outcome.page_count, reasons
        return paid

    def _local(self, filename: str, data: bytes, mime: str) -> ReadOutcome:
        outcome = ReadOutcome()
        try:
            read = read_document(data, mime, self.ocr)
        except (OcrUnavailable, ValueError, RuntimeError) as exc:
            log.warning("Could not read %s locally: %s", filename, exc)
            outcome.error = str(exc)
            return outcome
        outcome.text, outcome.source, outcome.page_count = read.text, read.source, read.page_count
        outcome.extraction = self.text_extractor.extract(read.text)
        return outcome

    def _try_sarvam(self, filename: str, data: bytes, mime: str) -> ReadOutcome:
        outcome = ReadOutcome()
        try:
            outcome.extraction, outcome.confidence = self.sarvam.extract_document(data, filename, mime)
            outcome.source = "sarvam"
        except (ExtractionError, requests.RequestException) as exc:
            log.warning("Sarvam could not extract %s: %s", filename, exc)
            outcome.error = str(exc)
        return outcome


def build_pipeline(settings, ocr: OcrEngine | None) -> Pipeline:
    mode = settings.extractor.lower()
    if mode == "rules":  # older name for "local"
        mode = "local"
    if mode not in MODES:
        raise ValueError(f"EXTRACTOR must be auto, local, sarvam or claude, not {settings.extractor!r}")

    text_extractor: Extractor = RuleExtractor()
    if mode == "claude":
        if not settings.anthropic_api_key:
            raise ValueError("EXTRACTOR=claude needs ANTHROPIC_API_KEY in .env")
        text_extractor = FallbackExtractor(LlmExtractor(settings.anthropic_api_key, settings.anthropic_model),
                                           RuleExtractor())

    if mode == "sarvam" and not settings.sarvam_api_key:
        raise ValueError("EXTRACTOR=sarvam needs SARVAM_API_KEY in .env")
    sarvam = None
    if mode != "local" and settings.sarvam_api_key:
        sarvam = SarvamExtractor(settings.sarvam_api_key, settings.sarvam_mode)
    return Pipeline(ocr=ocr, text_extractor=text_extractor, sarvam=sarvam, sarvam_first=mode == "sarvam")
