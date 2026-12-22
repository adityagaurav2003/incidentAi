import io
import warnings

import pytesseract
from fastapi import HTTPException
from langsmith import traceable
from PIL import Image, ImageOps, UnidentifiedImageError

from app.ai.tracing import trace_metadata

MAX_BYTES = 5 * 1024 * 1024
MAX_PIXELS = 12_000_000
FORMATS = {'PNG', 'JPEG', 'WEBP'}


@traceable(name='ocr_processing')
def extract(data: bytes) -> dict:
    if not data or len(data) > MAX_BYTES:
        raise HTTPException(413, 'Upload must be between 1 byte and 5 MB')
    try:
        with warnings.catch_warnings():
            warnings.simplefilter('error', Image.DecompressionBombWarning)
            with Image.open(io.BytesIO(data)) as probe:
                if probe.format not in FORMATS:
                    raise HTTPException(415, 'Supported image content: PNG, JPEG, WEBP')
                if probe.width * probe.height > MAX_PIXELS or max(probe.size) > 6000:
                    raise HTTPException(413, 'Image exceeds 12 megapixels or 6000 pixels per side')
                trace_metadata(ocr_width=probe.width, ocr_height=probe.height)
                probe.verify()
            with Image.open(io.BytesIO(data)) as original:
                image = ImageOps.autocontrast(ImageOps.exif_transpose(original).convert('L'))
                text = pytesseract.image_to_string(image, config='--psm 6', timeout=10).strip()
        if len(text) > 100000:
            raise HTTPException(413, 'Extracted text exceeds the incident log limit')
        return {
            'text': text,
            'warning': None if text else 'No readable text found. Try a sharper image or enter logs manually.',
        }
    except (Image.DecompressionBombError, Image.DecompressionBombWarning):
        raise HTTPException(413, 'Image exceeds safe decoding limits') from None
    except pytesseract.TesseractNotFoundError:
        raise HTTPException(
            503, 'Tesseract is not installed; use the Docker image or install Tesseract locally'
        ) from None
    except (UnidentifiedImageError, OSError, SyntaxError, ValueError):
        raise HTTPException(422, 'Invalid or corrupted image') from None
    except (RuntimeError, pytesseract.TesseractError):
        raise HTTPException(422, 'OCR could not read this image within the time limit') from None
