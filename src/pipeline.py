"""
pipeline.py
Orchestrates the full per-unit OCR pipeline:
  PDF → preprocess (debug only) → typhoon OCR → parse → validate → save JSON

Note: the preprocessed image is saved for debugging but is NOT fed to OCR.
typhoon_ocr.ocr_document() renders the PDF internally.
"""

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

from . import config, ocr, preprocess, validate

log = logging.getLogger(__name__)


# ──────────────────────────────────────────────
# LEGACY DATA CLASSES (kept for reference)
# ──────────────────────────────────────────────

@dataclass
class CandidateRow:
    number: int
    name: str
    party: str
    score: Optional[int]
    confidence: float = 1.0
    flagged: bool = False


@dataclass
class PartyRow:
    number: int
    party: str
    score: Optional[int]
    confidence: float = 1.0
    flagged: bool = False


@dataclass
class PollingUnitResult:
    unit_id: str
    table_type: str
    total_voters: Optional[int]
    turnout: Optional[int]
    ballots_used: Optional[int]
    good_ballots: Optional[int]
    bad_ballots: Optional[int]
    no_vote_ballots: Optional[int]
    remaining_ballots: Optional[int]
    reported_total: Optional[int]
    rows: list
    sum_ok: bool = True
    review_needed: bool = False


# ──────────────────────────────────────────────
# UNIT-ID PARSING
# ──────────────────────────────────────────────

def parse_unit_id(filename: str) -> tuple[str, int]:
    """
    Extract the polling unit number from a filename stem.
    Returns (zero_padded_str, int).
    Examples:
        "หน่วยที่_001.pdf"    → ("001", 1)
        "หน่วยที่_6_0001.pdf" → ("006", 6)
        "unit_12.pdf"         → ("012", 12)
    """
    stem = Path(filename).stem
    m = re.search(r"\d+", stem)
    if not m:
        log.warning(f"parse_unit_id: no digits found in '{filename}', using '000'")
        return ("000", 0)
    unit_int = int(m.group())
    return (str(unit_int).zfill(3), unit_int)


# ──────────────────────────────────────────────
# CORE PIPELINE FUNCTION
# ──────────────────────────────────────────────

def process_unit(pdf_path, tambon: str, unit_id: str) -> dict:
    """
    Full pipeline for one polling unit PDF:
      1. Render page image (for debug save)
      2. Preprocess image
      3. Optionally save debug image
      4. OCR the PDF directly via typhoon_ocr
      5. Detect table type
      6. Parse rows
      7. Validate
      8. Save result JSON (and review copy if needed)
      9. Return result dict
    """
    pdf_path = Path(pdf_path)
    log.info(f"[{tambon}/{unit_id}] processing {pdf_path.name} …")

    # ── 1–2. Render & preprocess (for debug image) ──
    image = preprocess.convert_pdf_to_image(pdf_path)
    cleaned = preprocess.preprocess(image)

    # ── 3. Save debug image ──
    if config.SAVE_DEBUG_IMAGES:
        debug_dir = config.OUTPUT_DIR / tambon / "debug_img"
        debug_dir.mkdir(parents=True, exist_ok=True)
        debug_path = debug_dir / f"{unit_id}.png"
        cleaned.save(debug_path)
        log.info(f"[{tambon}/{unit_id}] debug image → {debug_path}")

    json_dir = config.OUTPUT_DIR / tambon / "json"
    json_dir.mkdir(parents=True, exist_ok=True)
    review_dir = config.OUTPUT_DIR / tambon / "review"

    # ── helper ──────────────────────────────────────────────
    def _save(result: dict, filename: str) -> None:
        path = json_dir / filename
        with open(path, "w", encoding="utf-8") as f:
            json.dump(result, f, ensure_ascii=False, indent=2)
        log.info(f"[{tambon}/{unit_id}] ✓ saved → {path}")
        if result.get("review_needed"):
            review_dir.mkdir(parents=True, exist_ok=True)
            rev_path = review_dir / filename.replace("_result", "_REVIEW")
            with open(rev_path, "w", encoding="utf-8") as f:
                json.dump(result, f, ensure_ascii=False, indent=2)
            log.info(f"[{tambon}/{unit_id}] ⚠ review copy → {rev_path}")

    def _debug_md(markdown: str, label: str) -> None:
        if not config.SAVE_DEBUG_IMAGES:
            return
        md_dir = config.OUTPUT_DIR / tambon / "debug_img"
        md_dir.mkdir(parents=True, exist_ok=True)
        (md_dir / f"{unit_id}_{label}.md").write_text(markdown, encoding="utf-8")

    # ── 4a. แบ่งเขต — page 1 ────────────────────────────────
    log.info(f"[{tambon}/{unit_id}] OCR page 1 (แบ่งเขต) …")
    md_เขต = ocr.ocr_page(pdf_path, page_num=1)
    _debug_md(md_เขต, "p1")

    rows_เขต = ocr.parse_แบ่งเขต(md_เขต)
    log.info(f"[{tambon}/{unit_id}] แบ่งเขต: {len(rows_เขต)} rows")
    rows_เขต, summary_เขต = validate.validate(rows_เขต, "แบ่งเขต")

    result_เขต = {
        "tambon": tambon, "unit_id": unit_id,
        "table_type": "แบ่งเขต", "rows": rows_เขต, **summary_เขต,
    }
    _save(result_เขต, f"{unit_id}_result.json")

    # ── 4b. บัญชีรายชื่อ — pages 3‒5 (combined) ─────────────
    all_บัญชี_rows: list[dict] = []
    for page_num in config.BANCHAI_PAGES:
        try:
            log.info(f"[{tambon}/{unit_id}] OCR page {page_num} (บัญชีรายชื่อ) …")
            md = ocr.ocr_page(pdf_path, page_num=page_num)
            _debug_md(md, f"p{page_num}")
            page_rows = ocr.parse_บัญชีรายชื่อ(md)
            # Keep total row only from last page; skip intermediate total rows
            non_total = [r for r in page_rows if r.get("หมายเลข", -1) != 0]
            total_rows = [r for r in page_rows if r.get("หมายเลข", -1) == 0]
            all_บัญชี_rows.extend(non_total)
            if page_num == config.BANCHAI_PAGES[-1] and total_rows:
                all_บัญชี_rows.extend(total_rows)
        except Exception as e:
            log.warning(f"[{tambon}/{unit_id}] page {page_num} skipped: {e}")

    log.info(f"[{tambon}/{unit_id}] บัญชีรายชื่อ: {len(all_บัญชี_rows)} rows total")
    rows_บัญชี, summary_บัญชี = validate.validate(all_บัญชี_rows, "บัญชีรายชื่อ")

    result_บัญชี = {
        "tambon": tambon, "unit_id": unit_id,
        "table_type": "บัญชีรายชื่อ", "rows": rows_บัญชี, **summary_บัญชี,
    }
    _save(result_บัญชี, f"{unit_id}_บัญชี_result.json")

    # ── combined return for run_tambon.py ────────────────────
    return {
        "tambon": tambon,
        "unit_id": unit_id,
        "review_needed": result_เขต.get("review_needed") or result_บัญชี.get("review_needed"),
    }
