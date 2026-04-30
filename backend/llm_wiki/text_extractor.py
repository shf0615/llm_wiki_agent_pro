"""TextExtractor - Extract text from PDF, images, and text files.

Supports:
- PDF text extraction (with tables) via pdfplumber
- Image OCR via pytesseract + Pillow
- TXT/MD direct reading
- Extracted text caching to .wiki-meta/extracted/
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# Optional dependencies imported lazily in methods, but module-level
# references enable test mocking.
try:
    import pytesseract
except ImportError:  # pragma: no cover
    pytesseract = None  # type: ignore[assignment]

try:
    from PIL import Image
except ImportError:  # pragma: no cover
    Image = None  # type: ignore[misc, assignment]


class FileTooLargeError(Exception):
    """Raised when file exceeds MAX_FILE_SIZE_MB."""

    pass


class UnsupportedTypeError(Exception):
    """Raised when file type is not in SUPPORTED_TYPES."""

    pass


class TextExtractionError(Exception):
    """Raised when text extraction fails."""

    pass


@dataclass
class ExtractResult:
    """Result of text extraction."""

    source_id: str
    extracted_text: str
    text_path: str  # .wiki-meta/extracted/{source-id}.txt
    page_count: int | None  # PDF page count
    word_count: int
    confidence: float | None  # OCR confidence
    status: str  # done | failed
    error: str | None


class TextExtractor:
    """Extract text from source files and cache results."""

    SUPPORTED_TYPES = {"pdf", "md", "txt", "png", "jpg"}
    MAX_FILE_SIZE_MB = 50
    MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024

    # Page threshold for "oversized" PDFs
    OVERSIZED_PAGE_THRESHOLD = 500

    def __init__(self) -> None:
        """Initialize TextExtractor."""
        pass

    def extract(self, file_path: str, source_id: str, wiki_path: str) -> ExtractResult:
        """Extract text from file and cache to .wiki-meta/extracted/.

        Args:
            file_path: Absolute path to the source file.
            source_id: Unique source identifier.
            wiki_path: Absolute path to the wiki root directory.

        Returns:
            ExtractResult with extracted text and metadata.
        """
        path = Path(file_path)
        ext = path.suffix.lstrip(".").lower()

        # Handle jpeg alias
        if ext == "jpeg":
            ext = "jpg"

        # Validate file type
        if ext not in self.SUPPORTED_TYPES:
            return ExtractResult(
                source_id=source_id,
                extracted_text="",
                text_path="",
                page_count=None,
                word_count=0,
                confidence=None,
                status="failed",
                error=f"Unsupported file type: '{ext}'. Supported: {', '.join(sorted(self.SUPPORTED_TYPES))}",
            )

        # Validate file size
        try:
            file_size = path.stat().st_size
        except OSError as e:
            return ExtractResult(
                source_id=source_id,
                extracted_text="",
                text_path="",
                page_count=None,
                word_count=0,
                confidence=None,
                status="failed",
                error=f"Cannot access file: {e}",
            )

        if file_size > self.MAX_FILE_SIZE_BYTES:
            return ExtractResult(
                source_id=source_id,
                extracted_text="",
                text_path="",
                page_count=None,
                word_count=0,
                confidence=None,
                status="failed",
                error=(
                    f"File too large: {file_size / (1024 * 1024):.2f}MB "
                    f"(max {self.MAX_FILE_SIZE_MB}MB)"
                ),
            )

        # Prepare cache directory
        wiki_root = Path(wiki_path)
        extracted_dir = wiki_root / ".wiki-meta" / "extracted"
        extracted_dir.mkdir(parents=True, exist_ok=True)
        text_path = extracted_dir / f"{source_id}.txt"

        # Check cache
        if text_path.exists():
            try:
                cached_text = text_path.read_text(encoding="utf-8")
                word_count = len(cached_text.split())
                # For cached results, we don't have page_count/confidence stored
                # Return best-effort result
                return ExtractResult(
                    source_id=source_id,
                    extracted_text=cached_text,
                    text_path=str(text_path),
                    page_count=None,
                    word_count=word_count,
                    confidence=None,
                    status="done",
                    error=None,
                )
            except OSError as e:
                # Cache read failed, proceed with extraction
                pass

        # Extract based on file type
        try:
            if ext == "pdf":
                extracted_text, page_count = self._extract_pdf(str(path))
                confidence = None
            elif ext in ("png", "jpg"):
                extracted_text, confidence = self._extract_image(str(path))
                page_count = None
            elif ext in ("txt", "md"):
                extracted_text = self._extract_text(str(path))
                page_count = None
                confidence = None
            else:
                # Should not reach here due to earlier validation
                raise UnsupportedTypeError(f"Unsupported file type: {ext}")
        except FileTooLargeError:
            raise
        except UnsupportedTypeError:
            raise
        except Exception as e:
            return ExtractResult(
                source_id=source_id,
                extracted_text="",
                text_path=str(text_path),
                page_count=None,
                word_count=0,
                confidence=None,
                status="failed",
                error=f"Text extraction failed: {e}",
            )

        # Write cache
        try:
            text_path.write_text(extracted_text, encoding="utf-8")
        except OSError as e:
            return ExtractResult(
                source_id=source_id,
                extracted_text=extracted_text,
                text_path=str(text_path),
                page_count=page_count,
                word_count=len(extracted_text.split()),
                confidence=confidence,
                status="failed",
                error=f"Extraction succeeded but cache write failed: {e}",
            )

        word_count = len(extracted_text.split())

        # Warning for low OCR confidence
        warning_msg = None
        if confidence is not None and confidence < 0.5:
            warning_msg = f"Low OCR confidence: {confidence:.2f}. Please review the extracted text."

        error_msg = warning_msg

        return ExtractResult(
            source_id=source_id,
            extracted_text=extracted_text,
            text_path=str(text_path),
            page_count=page_count,
            word_count=word_count,
            confidence=confidence,
            status="done",
            error=error_msg,
        )

    def _extract_pdf(self, file_path: str) -> tuple[str, int]:
        """Extract text from PDF using pdfplumber.

        Args:
            file_path: Path to PDF file.

        Returns:
            Tuple of (extracted_text, page_count).

        Raises:
            TextExtractionError: If extraction fails.
        """
        try:
            import pdfplumber
        except ImportError as e:
            raise TextExtractionError(f"pdfplumber not installed: {e}")

        try:
            all_text_parts: list[str] = []
            page_count = 0

            with pdfplumber.open(file_path) as pdf:
                page_count = len(pdf.pages)

                # Handle oversized PDFs
                if page_count > self.OVERSIZED_PAGE_THRESHOLD:
                    # Extract first N pages with a notice
                    extract_pages = self.OVERSIZED_PAGE_THRESHOLD
                    for i, page in enumerate(pdf.pages[:extract_pages]):
                        page_text = page.extract_text() or ""
                        # Also try to extract tables
                        tables = page.extract_tables()
                        if tables:
                            table_texts = []
                            for table in tables:
                                rows = []
                                for row in table:
                                    row_text = " | ".join(
                                        str(cell) if cell is not None else "" for cell in row
                                    )
                                    rows.append(row_text)
                                table_texts.append("\n".join(rows))
                            if table_texts:
                                page_text += "\n\n[Tables]\n" + "\n\n".join(table_texts)
                        all_text_parts.append(page_text)

                    all_text = "\n\n".join(all_text_parts)
                    notice = (
                        f"[NOTE: This PDF has {page_count} pages. "
                        f"Only the first {extract_pages} pages were extracted "
                        f"due to size limits. Consider splitting the file.]\n\n"
                    )
                    return notice + all_text, page_count

                # Normal extraction
                for page in pdf.pages:
                    page_text = page.extract_text() or ""
                    # Also try to extract tables
                    tables = page.extract_tables()
                    if tables:
                        table_texts = []
                        for table in tables:
                            rows = []
                            for row in table:
                                row_text = " | ".join(
                                    str(cell) if cell is not None else "" for cell in row
                                )
                                rows.append(row_text)
                            table_texts.append("\n".join(rows))
                        if table_texts:
                            page_text += "\n\n[Tables]\n" + "\n\n".join(table_texts)
                    all_text_parts.append(page_text)

                all_text = "\n\n".join(all_text_parts)
                return all_text, page_count

        except Exception as e:
            raise TextExtractionError(f"PDF extraction failed: {e}")

    def _extract_image(self, file_path: str) -> tuple[str, float]:
        """Extract text from image using pytesseract OCR.

        Args:
            file_path: Path to image file.

        Returns:
            Tuple of (extracted_text, confidence).
            Confidence is average confidence across text blocks,
            or 0.0 if no text detected.

        Raises:
            TextExtractionError: If OCR fails.
        """
        if Image is None or pytesseract is None:
            raise TextExtractionError("OCR dependencies not installed (Pillow or pytesseract)")

        try:
            image = Image.open(file_path)

            # Convert to RGB if necessary (e.g., RGBA, P mode)
            if image.mode not in ("L", "RGB"):
                image = image.convert("RGB")

            # Get OCR data with confidence scores
            ocr_data = pytesseract.image_to_data(
                image, output_type=pytesseract.Output.DICT
            )

            # Collect text and confidence
            text_parts: list[str] = []
            confidences: list[float] = []

            for i, text in enumerate(ocr_data["text"]):
                conf_str = ocr_data["conf"][i]
                try:
                    conf = int(conf_str)
                except (ValueError, TypeError):
                    continue

                # pytesseract returns -1 for empty/noise blocks
                if conf > 0 and text.strip():
                    text_parts.append(text)
                    confidences.append(float(conf) / 100.0)

            extracted_text = " ".join(text_parts)

            # Calculate average confidence
            if confidences:
                avg_confidence = sum(confidences) / len(confidences)
            else:
                avg_confidence = 0.0

            return extracted_text, avg_confidence

        except Exception as e:
            raise TextExtractionError(f"OCR failed: {e}")

    def _extract_text(self, file_path: str) -> str:
        """Read text from TXT or MD file.

        Args:
            file_path: Path to text file.

        Returns:
            File contents as string.

        Raises:
            TextExtractionError: If reading fails.
        """
        path = Path(file_path)
        try:
            # Try UTF-8 first
            return path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            # Fallback to latin-1 (accepts any byte sequence)
            try:
                return path.read_text(encoding="latin-1")
            except Exception as e:
                raise TextExtractionError(f"Text file reading failed: {e}")
        except Exception as e:
            raise TextExtractionError(f"Text file reading failed: {e}")
