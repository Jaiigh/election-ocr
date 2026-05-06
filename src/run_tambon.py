"""
run_tambon.py
CLI entry point for batch-processing election PDFs by tambon (sub-district).

Usage examples:
    python -m src.run_tambon --all --export
    python -m src.run_tambon --tambon tambon_นอกเมือง --skip-existing --debug
    python -m src.run_tambon --all --export --skip-existing
"""

import argparse
import logging
import sys
from pathlib import Path

from . import config, export_csv, pipeline

log = logging.getLogger(__name__)


def _process_tambon(tambon_dir: Path, skip_existing: bool) -> dict:
    """Process all PDFs in one tambon directory. Returns per-tambon counters."""
    tambon = tambon_dir.name
    pdf_files = sorted(tambon_dir.glob("*.pdf"))

    counters = {"total": len(pdf_files), "ok": 0, "skipped": 0,
                "failed": 0, "review": 0, "failed_files": []}

    if not pdf_files:
        log.info(f"[{tambon}] no PDF files found")
        return counters

    for pdf_path in pdf_files:
        unit_str, _ = pipeline.parse_unit_id(pdf_path.name)
        json_path = config.OUTPUT_DIR / tambon / "json" / f"{unit_str}_result.json"

        if skip_existing and json_path.exists():
            log.info(f"[{tambon}/{unit_str}] skipped (result exists)")
            counters["skipped"] += 1
            continue

        try:
            result = pipeline.process_unit(pdf_path, tambon, unit_str)
            counters["ok"] += 1
            if result.get("review_needed"):
                counters["review"] += 1
        except Exception as e:
            log.error(f"[{tambon}/{unit_str}] FAILED: {e}", exc_info=True)
            counters["failed"] += 1
            counters["failed_files"].append(pdf_path.name)

    return counters


def main():
    parser = argparse.ArgumentParser(
        description="Batch OCR processor for Thai election PDFs"
    )
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--tambon", metavar="NAME",
                       help="Process one tambon folder by name")
    group.add_argument("--all", action="store_true",
                       help="Process all tambon folders in data/")
    parser.add_argument("--export", action="store_true",
                        help="After processing, export summary CSVs")
    parser.add_argument("--skip-existing", action="store_true",
                        help="Skip PDFs that already have a result JSON")
    parser.add_argument("--debug", action="store_true",
                        help="Enable DEBUG logging and save preprocessed images")
    args = parser.parse_args()

    # Configure logging
    log_level = logging.DEBUG if args.debug else logging.INFO
    logging.basicConfig(
        level=log_level,
        format="%(asctime)s [%(levelname)s] %(message)s"
    )

    if args.debug:
        config.SAVE_DEBUG_IMAGES = True
        log.debug("Debug mode enabled — preprocessed images will be saved")

    # Resolve tambon directories
    if args.all:
        tambon_dirs = sorted(
            p for p in config.DATA_DIR.iterdir() if p.is_dir()
        )
        if not tambon_dirs:
            log.error(f"No tambon subdirectories found in {config.DATA_DIR}")
            sys.exit(1)
    else:
        tambon_dir = config.DATA_DIR / args.tambon
        if not tambon_dir.is_dir():
            log.error(f"Tambon directory not found: {tambon_dir}")
            sys.exit(1)
        tambon_dirs = [tambon_dir]

    # Ensure output root exists
    config.OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

    # Process
    overall = {"total": 0, "ok": 0, "skipped": 0, "failed": 0, "review": 0}

    for tambon_dir in tambon_dirs:
        counters = _process_tambon(tambon_dir, skip_existing=args.skip_existing)

        # Per-tambon summary line
        print(
            f"{tambon_dir.name}: "
            f"{counters['total']} PDFs | "
            f"{counters['ok']} OK | "
            f"{counters['skipped']} skipped | "
            f"{counters['failed']} failed | "
            f"{counters['review']} flagged for review"
        )
        if counters["failed_files"]:
            for fn in counters["failed_files"]:
                print(f"  ✗ {fn}")

        for k in ("total", "ok", "skipped", "failed", "review"):
            overall[k] += counters[k]

    # Overall summary
    if len(tambon_dirs) > 1:
        print(
            f"\nOVERALL: "
            f"{overall['total']} PDFs | "
            f"{overall['ok']} OK | "
            f"{overall['skipped']} skipped | "
            f"{overall['failed']} failed | "
            f"{overall['review']} flagged for review"
        )

    # Export CSVs if requested
    if args.export:
        print("\nExporting CSVs …")
        export_csv.main()


if __name__ == "__main__":
    main()
