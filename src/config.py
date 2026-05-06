from pathlib import Path
import os
from dotenv import load_dotenv

# Explicit path so it works regardless of working directory
load_dotenv(dotenv_path=Path(__file__).parent.parent / ".env", override=True)

PROJECT_ROOT = Path(__file__).parent.parent
DATA_DIR     = PROJECT_ROOT / "data"
OUTPUT_DIR   = PROJECT_ROOT / "output"

TYPHOON_OCR_API_KEY = os.getenv("TYPHOON_OCR_API_KEY")

DPI            = 300
CONTRAST_FACTOR = 2.0
SHARP_FACTOR    = 1.5
UPSCALE_MIN_W   = 1200
CONFIDENCE_WARN = 0.75
SUM_TOLERANCE   = 2
API_SLEEP_SECONDS = 3
BANCHAI_PAGES     = [3, 4, 5]   # บัญชีรายชื่อ spans pages 3–5 of each PDF

SAVE_DEBUG_IMAGES = False   # set to True by run_tambon.py --debug flag

try:
    TAMBONS = [p.name for p in DATA_DIR.iterdir() if p.is_dir()]
except FileNotFoundError:
    TAMBONS = []
