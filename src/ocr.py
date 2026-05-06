"""
ocr.py
Typhoon OCR integration: PDF → markdown → structured row dicts.
Uses typhoon_ocr.ocr_document() which handles PDF rendering internally.
"""

import re
import time
import logging
from typing import Optional

from bs4 import BeautifulSoup
from typhoon_ocr import ocr_document

from .config import API_SLEEP_SECONDS, TYPHOON_OCR_API_KEY

log = logging.getLogger(__name__)


# ──────────────────────────────────────────────
# RAW OCR
# ──────────────────────────────────────────────

def ocr_page(pdf_path, page_num: int = 1) -> str:
    """Call typhoon OCR on a PDF page; returns raw markdown string."""
    result = ocr_document(str(pdf_path), page_num=page_num, api_key=TYPHOON_OCR_API_KEY)
    time.sleep(API_SLEEP_SECONDS)
    return result


# ──────────────────────────────────────────────
# TABLE-TYPE DETECTION
# ──────────────────────────────────────────────

def detect_table_type(markdown_text: str) -> str:
    """Return 'แบ่งเขต' or 'บัญชีรายชื่อ' based on keywords in the markdown.

    'แบ่งเขต' is checked first because แบ่งเขต forms always mention the phrase
    in their title, while 'บัญชีรายชื่อ' appears in both form types as part of
    the voter registration list phrase ('บัญชีรายชื่อผู้มีสิทธิเลือกตั้ง').
    """
    if "แบ่งเขต" in markdown_text:
        return "แบ่งเขต"
    if "แบบบัญชีรายชื่อ" in markdown_text or "หมายเลขของบัญชี" in markdown_text:
        return "บัญชีรายชื่อ"
    if ("ชื่อตัว" in markdown_text
            or "ชื่อ-นามสกุล" in markdown_text
            or "ผู้สมัคร" in markdown_text):
        return "แบ่งเขต"
    return "แบ่งเขต"


# ──────────────────────────────────────────────
# PRIVATE HELPERS
# ──────────────────────────────────────────────

_THAI_DIGITS = str.maketrans("๐๑๒๓๔๕๖๗๘๙", "0123456789")


def _thai_to_arabic(s: str) -> str:
    return s.translate(_THAI_DIGITS)


def _parse_score(cell_text: str) -> tuple[Optional[int], float]:
    """Parse a score cell. Returns (value, confidence).

    Handles formats like:
      "9 (เก้า)"        → 9
      "243 (สองร้อย...)" → 243
      "( )" / "()"      → None
      ""                → None
    Extracts the leading digit sequence before any space or parenthesis.
    """
    text = _thai_to_arabic(cell_text.strip())
    m = re.match(r"^([\d,]+)", text)
    if m:
        try:
            return int(m.group(1).replace(",", "")), 1.0
        except ValueError:
            pass
    return None, 0.5


def _best_table(soup: BeautifulSoup):
    """Return the HTML table with the most rows (the candidate/party table)."""
    tables = soup.find_all("table")
    if not tables:
        return None
    return max(tables, key=lambda t: len(t.find_all("tr")))


def _header_indices(table, *keywords_list) -> dict:
    """
    Build a mapping of {label: column_index} from header cells.
    Each column index is claimed exclusively — once matched it is not
    reused for a subsequent label.  This prevents "พรรค" in the party-
    number header text from stealing the slot that belongs to the name column.
    """
    thead = table.find("thead")
    header_row = thead.find("tr") if thead else table.find("tr")
    if not header_row:
        return {label: None for label, _ in keywords_list}

    cells = header_row.find_all(["th", "td"])
    texts = [c.get_text(strip=True) for c in cells]

    result = {}
    used = set()
    for label, keywords in keywords_list:
        idx = None
        for i, t in enumerate(texts):
            if i in used:
                continue
            if any(kw in t for kw in keywords):
                idx = i
                break
        if idx is not None:
            used.add(idx)
        result[label] = idx
    return result


def _row_cells(tr) -> list[str]:
    return [td.get_text(strip=True) for td in tr.find_all(["td", "th"])]


# ──────────────────────────────────────────────
# PARSE แบ่งเขต
# ──────────────────────────────────────────────

def parse_แบ่งเขต(markdown_text: str) -> list[dict]:
    """
    Parse a constituency (แบ่งเขต) HTML table from OCR markdown.
    Returns list of dicts with keys: เบอร์, ชื่อ, พรรค, คะแนน, confidence.
    """
    soup = BeautifulSoup(markdown_text, "lxml")
    table = _best_table(soup)
    if table is None:
        log.warning("parse_แบ่งเขต: no HTML table found in markdown")
        return []

    col = _header_indices(
        table,
        ("เบอร์",   ["เบอร์", "ลำดับ", "หมายเลข"]),
        ("ชื่อ",    ["ชื่อตัว", "ชื่อสกุล", "ชื่อ-นามสกุล", "ชื่อ"]),
        ("พรรค",    ["พรรค", "สังกัด"]),
        ("คะแนน",  ["คะแนน", "ได้คะแนน", "score"]),
    )
    log.debug(f"parse_แบ่งเขต column map: {col}")

    rows = []
    tbody = table.find("tbody") or table
    for tr in tbody.find_all("tr"):
        cells = _row_cells(tr)
        if not cells:
            continue

        def _get(key: str) -> str:
            idx = col.get(key)
            if idx is None or idx >= len(cells):
                return ""
            return cells[idx].strip()

        raw_num = _get("เบอร์")
        raw_name = _get("ชื่อ")

        # Skip header rows that leaked into tbody
        if raw_num in ("เบอร์", "ลำดับ", "ที่", "หมายเลข", ""):
            if not any(c for c in cells):
                continue

        # Skip withdrawn candidates
        if "ประกาศไม่รับสมัคร" in raw_name:
            continue

        # Detect total row (may use colspan so score is always the last cell)
        is_total = "รวม" in raw_num or "รวม" in raw_name

        if is_total:
            score_text = cells[-1] if cells else ""
            score, confidence = _parse_score(score_text)
            rows.append({
                "เบอร์": 0,
                "ชื่อ": "รวม",
                "พรรค": "",
                "คะแนน": score,
                "confidence": confidence,
            })
            continue

        score_text = _get("คะแนน")
        score, confidence = _parse_score(score_text)

        # Parse candidate number
        num_str = _thai_to_arabic(raw_num).replace(",", "").strip()
        try:
            num = int(num_str)
        except ValueError:
            log.debug(f"parse_แบ่งเขต: skipping row with unparseable เบอร์={raw_num!r}")
            continue

        rows.append({
            "เบอร์": num,
            "ชื่อ": raw_name,
            "พรรค": _get("พรรค"),
            "คะแนน": score,
            "confidence": confidence,
        })

    return rows


# ──────────────────────────────────────────────
# PARSE บัญชีรายชื่อ
# ──────────────────────────────────────────────

def parse_บัญชีรายชื่อ(markdown_text: str) -> list[dict]:
    """
    Parse a party-list (บัญชีรายชื่อ) HTML table from OCR markdown.
    Returns list of dicts with keys: หมายเลข, พรรค, คะแนน, confidence.
    """
    soup = BeautifulSoup(markdown_text, "lxml")
    table = _best_table(soup)
    if table is None:
        log.warning("parse_บัญชีรายชื่อ: no HTML table found in markdown")
        return []

    col = _header_indices(
        table,
        ("หมายเลข", ["หมายเลข", "เบอร์", "ลำดับ", "ที่"]),
        ("พรรค",    ["พรรค", "สังกัด", "ชื่อพรรค"]),
        ("คะแนน",  ["คะแนน", "ได้คะแนน", "score"]),
    )
    log.debug(f"parse_บัญชีรายชื่อ column map: {col}")

    rows = []
    tbody = table.find("tbody") or table
    for tr in tbody.find_all("tr"):
        cells = _row_cells(tr)
        if not cells:
            continue

        def _get(key: str) -> str:
            idx = col.get(key)
            if idx is None or idx >= len(cells):
                return ""
            return cells[idx].strip()

        raw_num = _get("หมายเลข")
        raw_party = _get("พรรค")

        # Skip header rows
        if raw_num in ("หมายเลข", "เบอร์", "ลำดับ", "ที่", ""):
            if not any(c for c in cells):
                continue

        # Detect total row
        is_total = "รวม" in raw_num or "รวม" in raw_party

        score_text = _get("คะแนน")
        score, confidence = _parse_score(score_text)

        if is_total:
            rows.append({
                "หมายเลข": 0,
                "พรรค": "รวม",
                "คะแนน": score,
                "confidence": confidence,
            })
            continue

        num_str = _thai_to_arabic(raw_num).replace(",", "").strip()
        try:
            num = int(num_str)
        except ValueError:
            log.debug(f"parse_บัญชีรายชื่อ: skipping row with unparseable หมายเลข={raw_num!r}")
            continue

        rows.append({
            "หมายเลข": num,
            "พรรค": raw_party,
            "คะแนน": score,
            "confidence": confidence,
        })

    return rows
