"""
export_csv.py
Read all output/*/json/*.json files and produce two summary CSVs:
  - เขต_results.csv      (constituency candidates)
  - บัญชีรายชื่อ_results.csv  (party list)
"""

import csv
import json
import logging
from pathlib import Path

from .config import OUTPUT_DIR

log = logging.getLogger(__name__)


def _load_all_results(output_dir: Path) -> list[dict]:
    """Load every *_result.json under output/*/json/."""
    results = []
    for json_path in sorted(output_dir.glob("*/json/*.json")):
        try:
            with open(json_path, encoding="utf-8") as f:
                results.append(json.load(f))
        except Exception as e:
            log.warning(f"Could not load {json_path}: {e}")
    return results


def export_เขต(output_dir: Path) -> None:
    """Write constituency results to เขต_results.csv."""
    results = _load_all_results(output_dir)

    rows_out = []
    for r in results:
        if r.get("table_type") != "แบ่งเขต":
            continue
        tambon = r.get("tambon", "")
        unit_id = int(r.get("unit_id", 0))
        for row in r.get("rows", []):
            if row.get("เบอร์", -1) == 0:
                continue
            name = row.get("ชื่อ", "")
            if "ประกาศไม่รับสมัคร" in name:
                continue
            score = row.get("คะแนน")
            rows_out.append({
                "ตำบล": tambon,
                "หน่วยที่": unit_id,
                "เบอร์ผู้สมัคร": row.get("เบอร์", ""),
                "พรรค": row.get("พรรค", ""),
                "ชื่อผู้สมัคร": name,
                "คะแนน": score if score is not None else "",
            })

    # Sort: ตำบล ASC, หน่วยที่ ASC (zero-padded strings sort correctly), เบอร์ ASC
    rows_out.sort(key=lambda x: (x["ตำบล"], x["หน่วยที่"], x["เบอร์ผู้สมัคร"]))

    out_path = output_dir / "เขต_results.csv"
    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["ตำบล", "หน่วยที่", "เบอร์ผู้สมัคร", "พรรค", "ชื่อผู้สมัคร", "คะแนน"]
        )
        writer.writeheader()
        writer.writerows(rows_out)

    print(f"✓ เขต_results.csv: {len(rows_out)} rows → {out_path}")
    log.info(f"✓ saved → {out_path}")


def export_บัญชีรายชื่อ(output_dir: Path) -> None:
    """Write party-list results to บัญชีรายชื่อ_results.csv."""
    results = _load_all_results(output_dir)

    rows_out = []
    for r in results:
        if r.get("table_type") != "บัญชีรายชื่อ":
            continue
        tambon = r.get("tambon", "")
        unit_id = int(r.get("unit_id", 0))
        for row in r.get("rows", []):
            num = row.get("หมายเลข", -1)
            if num == 0:
                continue
            score = row.get("คะแนน")
            rows_out.append({
                "ตำบล": tambon,
                "หน่วยที่": unit_id,
                "หมายเลขพรรค": num,
                "พรรค": row.get("พรรค", ""),
                "คะแนน": score if score is not None else "",
            })

    rows_out.sort(key=lambda x: (x["ตำบล"], x["หน่วยที่"], x["หมายเลขพรรค"]))

    out_path = output_dir / "บัญชีรายชื่อ_results.csv"
    with open(out_path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(
            f,
            fieldnames=["ตำบล", "หน่วยที่", "หมายเลขพรรค", "พรรค", "คะแนน"]
        )
        writer.writeheader()
        writer.writerows(rows_out)

    print(f"✓ บัญชีรายชื่อ_results.csv: {len(rows_out)} rows → {out_path}")
    log.info(f"✓ saved → {out_path}")


def main():
    export_เขต(OUTPUT_DIR)
    export_บัญชีรายชื่อ(OUTPUT_DIR)


if __name__ == "__main__":
    main()
