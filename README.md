# Thai Election OCR Pipeline

Extracts handwritten vote tallies from Thai election PDFs using the Typhoon OCR API.
Outputs two CSV files: one for แบ่งเขต (constituency) and one for บัญชีรายชื่อ (party list).

---

## Requirements

- Python 3.10+
- Conda environment (recommended)
- [Poppler](https://poppler.freedesktop.org/) (system dependency for PDF rendering)
- A Typhoon OCR API key from [opentyphoon.ai](https://opentyphoon.ai)

---

## Installation

**1. Install Poppler**
```bash
conda install -c conda-forge poppler
```

**2. Install Python dependencies**
```bash
python -m pip install -r requirements.txt
```

**3. Create a `.env` file** in the project root:
```
TYPHOON_OCR_API_KEY=your_api_key_here
```

---

## Data Setup

Place PDF files inside `data/` under a subfolder named after each tambon:

```
data/
├── ตำบลนาบ่อคำ/
│   ├── หน่วยที่ 1.pdf
│   ├── หน่วยที่ 2.pdf
│   └── ...
├── ตำบลลานดอกไม้/
└── ...
```

Each PDF must contain:
- **Page 1** — แบ่งเขต (constituency) vote table
- **Pages 3–5** — บัญชีรายชื่อ (party list) vote tables

---

## Running

All commands must be run from the project root.

**Process one tambon and export CSVs:**
```bash
python -m src.run_tambon --tambon ตำบลนาบ่อคำ --export
```

**Process all tambons and export:**
```bash
python -m src.run_tambon --all --export
```

**Skip PDFs already processed:**
```bash
python -m src.run_tambon --all --export --skip-existing
```

**Debug mode** (saves preprocessed images and raw OCR markdown):
```bash
python -m src.run_tambon --tambon ตำบลนาบ่อคำ --debug
```

**Export CSVs only** (from existing JSON results):
```bash
python -m src.export_csv
```

---

## Output

```
output/
├── เขต_results.csv            # constituency results (all tambons)
├── บัญชีรายชื่อ_results.csv    # party list results (all tambons)
└── {tambon}/
    ├── json/                  # one JSON per unit per form type
    ├── review/                # units flagged for manual review
    └── debug_img/             # preprocessed images & raw markdown (--debug only)
```

**เขต_results.csv columns:** `ตำบล, หน่วยที่, เบอร์ผู้สมัคร, พรรค, ชื่อผู้สมัคร, คะแนน`

**บัญชีรายชื่อ_results.csv columns:** `ตำบล, หน่วยที่, หมายเลขพรรค, พรรค, คะแนน`

Both CSVs are UTF-8 with BOM — open directly in Excel without encoding issues.

---

## Manual Corrections

Units flagged for review (sum mismatch or low-confidence rows) are saved to `output/{tambon}/review/`. Edit the corresponding JSON in `output/{tambon}/json/`, then re-run:
```bash
python -m src.export_csv
```
