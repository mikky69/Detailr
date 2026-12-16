"""Registers Liberation Sans (SIL Open Font Licence) so PDFs can print ², Ø, Δ, ≤ etc."""
import os

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont

HERE = os.path.dirname(__file__)
REG, BOLD = "Helvetica", "Helvetica-Bold"
try:
    pdfmetrics.registerFont(TTFont("DSans", os.path.join(HERE, "LiberationSans-Regular.ttf")))
    pdfmetrics.registerFont(TTFont("DSans-Bold", os.path.join(HERE, "LiberationSans-Bold.ttf")))
    REG, BOLD = "DSans", "DSans-Bold"
except Exception:  # pragma: no cover
    pass
