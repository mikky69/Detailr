"""Demo using real bars from the VITA NOVA column starter sheet."""
import os
from detailr.bars import StarterBar
from detailr.titleblock import TitleInfo
from detailr.export import export_starter_sheet
from detailr.validate import validate_marks

bars = [StarterBar("4Y16-1", 3550, 1630, 300), StarterBar("2Y16-2", 1750, 1630, 300),
        StarterBar("4Y16-4", 3400, 1480, 300), StarterBar("2Y16-5", 1550, 1480, 300)]
print(validate_marks(["4Y16-1", "603Y1-4", "Y50-8-50", "Y12-24-250", "Y12-24-150"]))
os.makedirs("out", exist_ok=True)
info = TitleInfo(firm="Your Firm", project="VITA NOVA GROUP ESTATE", client="Vita Nova Group",
                 drawing="Column starter bars - Footing F-1", date="2026-12-08")
export_starter_sheet("out/starters.pdf", bars, info)
