"""Actual local Tesseract smoke check; no API calls or persistent image files."""

import io
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from PIL import Image, ImageDraw, ImageFont

from app.services.ocr import extract

image = Image.new('RGB', (1200, 140), 'white')
ImageDraw.Draw(image).text((30, 40), 'ERROR connection timeout', font=ImageFont.load_default(size=40), fill='black')
buffer = io.BytesIO()
image.save(buffer, format='PNG')
result = extract(buffer.getvalue())
assert 'connection' in result['text'].lower() and 'timeout' in result['text'].lower(), result
print('Actual Tesseract extraction passed:', result['text'])
