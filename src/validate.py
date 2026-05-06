"""
validate.py
Cross-check extracted vote totals and flag low-confidence rows.
"""

import logging
from typing import Optional

from .config import CONFIDENCE_WARN, SUM_TOLERANCE

log = logging.getLogger(__name__)


def validate(rows: list[dict], table_type: str) -> tuple[list[dict], dict]:
    """
    Mutate each row dict by adding a 'flagged' key, then return
    (rows, summary_dict).

    summary_dict keys:
        sum_ok         – bool | None (None when there is no reported total)
        extracted_sum  – int
        reported_total – int | None
        flagged_count  – int
        review_needed  – bool
    """
    id_field = "เบอร์" if table_type == "แบ่งเขต" else "หมายเลข"

    # Flag individual rows
    for row in rows:
        is_total_row = row.get(id_field, -1) == 0
        low_conf = row.get("confidence", 1.0) < CONFIDENCE_WARN
        missing_score = row.get("คะแนน") is None and not is_total_row
        row["flagged"] = low_conf or missing_score

    data_rows = [r for r in rows if r.get(id_field, -1) != 0]
    extracted_sum: int = sum(
        r["คะแนน"] for r in data_rows if r.get("คะแนน") is not None
    )

    total_row = next((r for r in rows if r.get(id_field, -1) == 0), None)
    reported_total: Optional[int] = total_row["คะแนน"] if total_row else None

    if reported_total is not None:
        diff = abs(extracted_sum - reported_total)
        sum_ok: Optional[bool] = diff <= SUM_TOLERANCE
        if not sum_ok:
            log.warning(
                f"SUM MISMATCH: extracted={extracted_sum}, "
                f"reported={reported_total}, diff={diff}"
            )
    else:
        sum_ok = None

    flagged_count = sum(1 for r in rows if r.get("flagged"))
    if flagged_count:
        log.warning(f"{flagged_count} low-confidence row(s) flagged")

    # review_needed only on a known mismatch (sum_ok is False), not on None
    review_needed = (sum_ok is False) or flagged_count > 0

    summary = {
        "sum_ok": sum_ok,
        "extracted_sum": extracted_sum,
        "reported_total": reported_total,
        "flagged_count": flagged_count,
        "review_needed": review_needed,
    }
    return rows, summary
