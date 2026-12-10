#!/usr/bin/env python3
"""
Author-Coded Dataset Loader — Codebook v1.4
Maps structured research datasets (AIGS, AidData GCDFv3, ...) onto the
SPE_Encoding schema per load_config.json and appends new records.

Usage:
    python3 load.py                          # all enabled datasets
    python3 load.py --source AIGS_Feldstein  # one dataset only
    python3 load.py --dry-run                # preview without writing
    python3 load.py --migrate-only           # add v1.3 columns to existing CSV
"""

import argparse
import csv
import json
import re
import sys
from pathlib import Path

try:
    import openpyxl
    HAS_OPENPYXL = True
except ImportError:
    HAS_OPENPYXL = False

try:
    import numbers_parser
    HAS_NUMBERS = True
except ImportError:
    HAS_NUMBERS = False

TOOLS = Path(__file__).resolve().parent
LAMPERT = TOOLS.parent  # project root; dataset paths in load_config.json are relative to it
OUTPUT_CSV = LAMPERT / "SPE_Encoding (csv).csv"
CONFIG_FILE = TOOLS / "load_config.json"

# v1.4 full schema
FIELDNAMES = [
    "record_id", "source_url", "source_type", "source_language", "country",
    "buyer", "vendor", "vendor_chinese", "vendor_nationality", "event_type", "deal_type", "tech_type",
    "dual_use_flag", "surveil_enablers", "private_buyer", "event_date", "date_basis",
    "financing_mentioned", "financing_terms_raw", "evidence_snippet",
    "confidence", "needs_review",
    "coding_method", "source_dataset", "license", "source_origin",
]

# Vendor string → ISO-3166 alpha-3 nationality (CHN, ISR, USA, FRA, GBR, DEU, ITA, ARE, CAN, FIN, PRT, WES, MIX, unclear)
VENDOR_NATIONALITY: dict[str, str] = {
    "Huawei": "CHN", "ZTE": "CHN", "Hikvision": "CHN", "Dahua": "CHN",
    "SenseTime": "CHN", "Alibaba": "CHN", "Alibaba Cloud": "CHN",
    "Uniview": "CHN", "Meiya Pico": "CHN", "other_chinese": "CHN",
    "China Development Bank (CDB)": "CHN",
    "Export-Import Bank of China (China Eximbank)": "CHN",
    "Industrial and Commercial Bank of China (ICBC)": "CHN",
    "People's Bank of China (PBC)": "CHN",
    "Bank of China (BOC)": "CHN",
    "China Ministry of Commerce": "CHN",
    "China Ministry of Culture": "CHN",
    "China Ministry of Science & Technology": "CHN",
    "China International Development Cooperation Agency (CIDCA)|China Ministry of Commerce": "CHN",
    "China Development Bank (CDB)|Export-Import Bank of China (China Eximbank)": "CHN",
    "China Geological Survey|Unspecified Chinese Government Institution": "CHN",
    "Unspecified Chinese Government Institution": "CHN",
    "Chinese Embassy": "CHN",
    "Hanban (Confucius Institute Headquarters)": "CHN",
    "China Mobile International": "CHN",
    "China State Construction Engineering Corporation (CSCEC)": "CHN",
    "National Development and Reform Commission (NDRC)": "CHN",
    "All-China Women's Federation (ACWF)": "CHN",
    "NSO Group": "ISR", "Cellebrite": "ISR", "Circles": "ISR",
    "Verint": "ISR", "Israeli co. (unnamed)": "ISR",
    "Gamma Group": "GBR", "BAE Systems": "GBR", "BAE": "GBR",
    "Idemia": "FRA", "Thales": "FRA",
    "Veridos": "DEU", "Veridos (German)": "DEU",
    "Hacking Team": "ITA",
    "Sandvine": "CAN",
    "Palantir": "USA", "Honeywell": "USA", "Microsoft": "USA", "Google": "USA",
    "EDGE Group": "ARE", "G42": "ARE",
    "Nokia": "FIN",
    "Vision Box": "PRT",
    "Ericsson": "SWE",
    "NEXCOM": "TWN",
    "COMSA Industrial": "ESP",
    "Etel 88 S.A.": "ESP",
    "Tactis / CeRyx": "FRA",
    "AGT International": "ISR",
    "DarkMatter": "ARE",
    "Presight": "ARE",
    "IDEMIA": "FRA",
    "Cires Technologies / Tanger Med Utilities": "MAR",
    "Finatech Group": "MAR",
    "Alomra Group International": "MAR",
    "Al Omra": "MAR",
    "China Communications Construction Company (CCCC)": "CHN",
    "Multiple (Huawei, Hikvision, NEC, IBM)": "MIX",
    "Multiple (Huawei, Hikvision, NEC, IBM, SenseTime)": "MIX",
    "other_western": "WES",
    "unclear": "unclear", "": "unclear",
}


def _vendor_nationality(vendor: str) -> str:
    return VENDOR_NATIONALITY.get(vendor.strip(), "unclear")

V13_FIELDS = {"coding_method", "source_dataset", "license", "source_origin"}

# ---------------------------------------------------------------------------
# AIGS tag → field mappings
# ---------------------------------------------------------------------------
TECH_TAG_RULES = [
    (["safe city", "smart city", "intelligent video surveillance", "cctv"], "safe_city"),
    (["facial recognition", "abc/facial recognition", "face recognition", "biometric"], "facial_recognition"),
    (["smart policing", "predictive policing"], "smart_policing"),
    (["sm monitoring", "social media"], "social_media_surveillance"),
    (["infrastructure/iot", "infrastructure", "5g", "data center", "iot"], "telecom_dual_use"),
]

VENDOR_TAG_RULES = [
    (["huawei"],                       ("Huawei",           True)),
    (["hikvision"],                    ("Hikvision",        True)),
    (["dahua"],                        ("Dahua",            True)),
    (["zte"],                          ("ZTE",              True)),
    (["uniview"],                      ("Uniview",          True)),
    (["sensetime"],                    ("other_chinese",    True)),
    (["alibaba"],                      ("other_chinese",    True)),
    (["china mobile"],                 ("other_chinese",    True)),
    (["meiya pico"],                   ("other_chinese",    True)),
    (["haite"],                        ("other_chinese",    True)),
    (["honeywell"],                    ("Honeywell",        False)),
    (["nokia"],                        ("Nokia",            False)),
    (["ericsson"],                     ("Ericsson",         False)),
    (["nso group", "nso"],             ("NSO Group",        False)),
    (["anyvision", "oosto"],           ("AnyVision/Oosto",  False)),
    (["nice systems"],                 ("Nice Systems",     False)),
    (["thales"],                       ("Thales",           False)),
    (["bae"],                          ("other_western",    False)),
    (["microsoft"],                    ("other_western",    False)),
    (["google"],                       ("other_western",    False)),
    (["ibm"],                          ("other_western",    False)),
    (["nec"],                          ("other_western",    False)),
    (["agt"],                          ("other_western",    False)),
    (["briefcam"],                     ("other_western",    False)),
    (["veridos"],                      ("other_western",    False)),
    (["vision-box", "vision box"],     ("other_western",    False)),
    (["axxonsoft"],                    ("other",            False)),
]

# ---------------------------------------------------------------------------
# AidData sector → schema field mappings
# ---------------------------------------------------------------------------
AIDDATA_SECTOR_TO_TECH_TYPE = {
    "COMMUNICATIONS":                            "telecom_dual_use",
    "ENERGY":                                    "energy_infrastructure",
    "TRANSPORT AND STORAGE":                     "transport_infrastructure",
    "INDUSTRY, MINING, CONSTRUCTION":            "construction_infrastructure",
    "WATER SUPPLY AND SANITATION":               "utility_infrastructure",
    "BANKING AND FINANCIAL SERVICES":            "financial_services",
    "GOVERNMENT AND CIVIL SOCIETY":              "governance_infrastructure",
    "OTHER SOCIAL INFRASTRUCTURE AND SERVICES":  "social_infrastructure",
    "OTHER MULTISECTOR":                         "multi_sector",
    "UNALLOCATED/UNSPECIFIED":                   "infrastructure",
    "GENERAL BUDGET SUPPORT":                    "budget_support",
    "HEALTH":                                    "health",
    "EDUCATION":                                 "education",
    "AGRICULTURE, FORESTRY, FISHING":            "agriculture",
    "TRADE POLICIES AND REGULATIONS":            "trade",
    "EMERGENCY RESPONSE":                        "humanitarian",
    "DEVELOPMENTAL FOOD AID/FOOD SECURITY ASSISTANCE": "humanitarian",
    "BUSINESS AND OTHER SERVICES":               "business_services",
}

AIDDATA_SECTOR_TO_DEAL_TYPE = {
    "COMMUNICATIONS":                            "infrastructure",
    "ENERGY":                                    "infrastructure",
    "TRANSPORT AND STORAGE":                     "infrastructure",
    "INDUSTRY, MINING, CONSTRUCTION":            "infrastructure",
    "WATER SUPPLY AND SANITATION":               "infrastructure",
    "GOVERNMENT AND CIVIL SOCIETY":              "infrastructure",
    "OTHER SOCIAL INFRASTRUCTURE AND SERVICES":  "infrastructure",
    "OTHER MULTISECTOR":                         "infrastructure",
    "UNALLOCATED/UNSPECIFIED":                   "infrastructure",
    "BANKING AND FINANCIAL SERVICES":            "financing",
    "GENERAL BUDGET SUPPORT":                    "financing",
    "HEALTH":                                    "other",
    "EDUCATION":                                 "other",
    "AGRICULTURE, FORESTRY, FISHING":            "other",
    "TRADE POLICIES AND REGULATIONS":            "other",
    "EMERGENCY RESPONSE":                        "other",
    "DEVELOPMENTAL FOOD AID/FOOD SECURITY ASSISTANCE": "other",
    "BUSINESS AND OTHER SERVICES":               "other",
}

# H1 sectors: infrastructure that creates lock-in pathway
AIDDATA_H1_SECTORS = {
    "COMMUNICATIONS", "ENERGY", "TRANSPORT AND STORAGE",
    "INDUSTRY, MINING, CONSTRUCTION", "GOVERNMENT AND CIVIL SOCIETY",
    "OTHER MULTISECTOR", "UNALLOCATED/UNSPECIFIED",
    "WATER SUPPLY AND SANITATION", "OTHER SOCIAL INFRASTRUCTURE AND SERVICES",
}

# source_origin inference for migrating existing llm_extracted rows
_ORIGIN_FROM_SOURCE_TYPE = {
    "chinese_state":    "chinese_vendor",
    "buyer_gov":        "govt_tender",
    "press":            "press",
    "ngo_thinktank":    "ngo",
    "research_dataset": "neutral_research",
    "other":            "",
}

# ---------------------------------------------------------------------------
# Schema migration (v1.2 → v1.3)
# ---------------------------------------------------------------------------
def migrate_csv(csv_path: Path) -> bool:
    """Add v1.3 provenance columns to existing records if missing. No-op if already current."""
    if not csv_path.exists():
        return False
    with open(csv_path, newline="", encoding="utf-8") as f:
        reader = csv.DictReader(f)
        existing_fields = set(reader.fieldnames or [])
        if V13_FIELDS.issubset(existing_fields):
            return False
        rows = list(reader)

    print(f"Migrating {csv_path.name} to v1.3 schema ({len(rows)} existing rows)...")
    for row in rows:
        row.setdefault("coding_method", "llm_extracted")
        row.setdefault("source_dataset", "")
        row.setdefault("license", "")
        st = row.get("source_type", "")
        vc = row.get("vendor_chinese", "FALSE")
        if st == "vendor":
            row.setdefault("source_origin", "chinese_vendor" if vc == "TRUE" else "rival_vendor")
        else:
            row.setdefault("source_origin", _ORIGIN_FROM_SOURCE_TYPE.get(st, ""))

    with open(csv_path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES, quoting=csv.QUOTE_ALL, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(rows)

    print("  Migration complete.")
    return True


# ---------------------------------------------------------------------------
# Deduplication index
# ---------------------------------------------------------------------------
def load_existing(csv_path: Path) -> tuple[set, set]:
    used_ids, used_norm = set(), set()
    if not csv_path.exists():
        return used_ids, used_norm
    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            used_ids.add(row.get("record_id", ""))
            norm = row.get("evidence_snippet", "")[:55].lower().strip()
            if norm:
                used_norm.add(norm)
    return used_ids, used_norm


# ---------------------------------------------------------------------------
# Tag parsing helpers
# ---------------------------------------------------------------------------
def _parse_tags(tags_str: str) -> list[str]:
    return [t.strip().lower() for t in (tags_str or "").split(",") if t.strip()]


def _tech_from_tags(tags: list[str]) -> str:
    joined = " ".join(tags)
    for keywords, result in TECH_TAG_RULES:
        if any(k in joined for k in keywords):
            return result
    return "unclear"


def _vendor_from_tags(tags: list[str]) -> tuple[str, str]:
    joined = " ".join(tags)
    for keywords, (vendor, is_chinese) in VENDOR_TAG_RULES:
        if any(k in joined for k in keywords):
            return vendor, "TRUE" if is_chinese else "FALSE"
    return "unclear", "FALSE"


def _dual_use_from_tech(tech_type: str) -> str:
    if tech_type in ("safe_city", "facial_recognition", "smart_policing", "social_media_surveillance"):
        return "clearly_repressive"
    if tech_type == "telecom_dual_use":
        return "dual_use"
    return "unclear"


def _deal_type_from_tech(tech_type: str) -> str:
    if tech_type in ("safe_city", "facial_recognition", "smart_policing", "social_media_surveillance"):
        return "surveillance"
    if tech_type == "telecom_dual_use":
        return "infrastructure"
    return "unclear"


def _confidence(buyer, event_type, tech_type, dual_use_flag) -> str:
    n = sum([buyer != "unclear", event_type != "unclear",
             tech_type != "unclear", dual_use_flag != "unclear"])
    return "high" if n == 4 else "medium" if n >= 2 else "low"


def _make_id(country: str, source_dataset: str, year: str, used_ids: set) -> str:
    ds = re.sub(r"[^A-Za-z0-9]", "", source_dataset)[:12]
    base = f"{country}_{ds}_{year}"
    n, rid = 1, f"{country}_{ds}_{year}_01"
    while rid in used_ids:
        n += 1
        rid = f"{base}_{n:02d}"
    used_ids.add(rid)
    return rid


# ---------------------------------------------------------------------------
# Dataset-specific row mappers
# ---------------------------------------------------------------------------
def map_aigs_row(row: dict, cfg: dict, used_ids: set):
    country_raw = (row.get(cfg.get("country_col", "Country")) or "").strip()
    country = cfg.get("country_map", {}).get(country_raw)
    if not country:
        return None

    title    = (row.get(cfg.get("title_col",  "Title"),    "") or "").strip()
    abstract = (row.get("Abstract",                         "") or "").strip()
    year_raw = (row.get(cfg.get("year_col",   "Year"),     "") or "").strip()
    tags_raw = (row.get(cfg.get("tags_col",   "Key Tags"), "") or "")

    if "duplicate" in title.lower():
        return None

    tags         = _parse_tags(tags_raw)
    year         = year_raw if re.match(r"20\d\d", year_raw) else ""
    event_date   = f"{year}-01-01" if year else ""
    tech_type    = _tech_from_tags(tags)
    vendor, vc   = _vendor_from_tags(tags)
    dual_use     = _dual_use_from_tech(tech_type)
    deal_type    = _deal_type_from_tech(tech_type)
    buyer        = "unclear"   # AIGS does not code buyer
    event_type   = "unclear"   # AIGS does not code event_type
    snippet      = (abstract or title)[:500]
    conf         = _confidence(buyer, event_type, tech_type, dual_use)
    nr           = "TRUE" if (event_type == "unclear" or conf == "low") else "FALSE"
    record_id    = _make_id(country, cfg["source_dataset"], year or "XXXX", used_ids)

    return {
        "record_id":          record_id,
        "source_url":         cfg.get("source_url_default", ""),
        "source_type":        "research_dataset",
        "source_language":    "en",
        "country":            country,
        "buyer":              buyer,
        "vendor":             vendor,
        "vendor_chinese":     vc,
        "vendor_nationality": _vendor_nationality(vendor),
        "event_type":         event_type,
        "deal_type":          deal_type,
        "tech_type":          tech_type,
        "dual_use_flag":      dual_use,
        "surveil_enablers":   "FALSE",
        "private_buyer":      "FALSE",
        "event_date":         event_date,
        "date_basis":         "estimated",
        "financing_mentioned":"FALSE",
        "financing_terms_raw":"",
        "evidence_snippet":   snippet,
        "confidence":         conf,
        "needs_review":       nr,
        "coding_method":      "author_coded",
        "source_dataset":     cfg["source_dataset"],
        "license":            cfg.get("license", ""),
        "source_origin":      "neutral_research",
    }


def map_aiddata_row(row: dict, cfg: dict, used_ids: set):
    """Map AidData GCDFv3 row → SPE_Encoding schema. Filters to H1/H2-relevant rows only."""
    country = str(row.get("Recipient ISO-3") or "").strip()
    if country not in {"EGY", "ARE", "MAR"}:
        return None

    if str(row.get("Recommended For Aggregates") or "").strip() != "Yes":
        return None

    sector = str(row.get("Sector Name") or "").strip()
    flow   = str(row.get("Flow Type Simplified") or "").strip()
    infra_flag = str(row.get("Infrastructure") or "").strip().lower() in ("true", "yes", "1")

    is_loan = flow == "Loan"
    is_h1   = sector in AIDDATA_H1_SECTORS
    if not (is_loan or is_h1 or infra_flag):
        return None  # skip health, education, food aid, etc.

    title       = str(row.get("Title") or "").strip()
    description = str(row.get("Description") or "").strip()
    year_raw    = row.get("Commitment Year")
    year        = f"{year_raw:.0f}" if year_raw else ""
    funder      = str(row.get("Funding Agencies") or "").strip()
    buyer_raw   = str(row.get("Direct Receiving Agencies") or "").strip()
    buyer       = buyer_raw or "unclear"
    status      = str(row.get("Status") or "").strip()
    amt         = row.get("Amount (Constant USD 2021)")
    ir          = row.get("Interest Rate")
    mat         = row.get("Maturity")
    grace       = row.get("Grace Period")
    grant_elem  = row.get("Grant Element (OECD Cash-Flow)")
    export_bc   = str(row.get("Export Buyer's Credit") or "").strip().lower() in ("true", "yes", "1")

    # Source URL — first pipe-delimited entry
    url_raw    = str(row.get("Source URLs") or "").strip()
    source_url = url_raw.split("|")[0].strip() if url_raw else cfg.get("source_url_default", "")

    # Event type
    if status == "Pipeline: Commitment":
        event_type = "announcement_only"
    elif is_loan:
        event_type = "financing"
    elif status == "Completion":
        event_type = "delivery"
    elif status == "Implementation":
        event_type = "deployment"
    else:
        event_type = "announcement_only"

    tech_type = AIDDATA_SECTOR_TO_TECH_TYPE.get(sector, "infrastructure")
    deal_type = AIDDATA_SECTOR_TO_DEAL_TYPE.get(sector, "infrastructure")

    if sector == "COMMUNICATIONS":
        dual_use = "dual_use"
    elif deal_type in ("financing", "other"):
        dual_use = "not_surveillance"
    else:
        dual_use = "not_surveillance"

    # Financing terms
    financing_mentioned = "TRUE" if is_loan else "FALSE"
    terms_parts = []
    if flow:
        terms_parts.append(f"Flow:{flow}")
    if ir is not None:
        terms_parts.append(f"IR:{ir:.2f}%")
    if mat is not None:
        terms_parts.append(f"Mat:{mat:.0f}yr")
    if grace:
        terms_parts.append(f"Grace:{grace:.0f}yr")
    if grant_elem is not None:
        terms_parts.append(f"GrantElem:{grant_elem:.1f}%")
    if export_bc:
        terms_parts.append("ExportBuyersCredit")
    financing_terms_raw = " | ".join(terms_parts)

    # Evidence snippet: title + amount tag + first ~350 chars of description
    amt_tag = f" [USD {amt/1e6:.1f}M const-2021]" if amt else ""
    snippet = f"{title}{amt_tag}. {description[:350]}".strip()[:600]

    has_amt = amt is not None
    has_ir  = ir  is not None
    conf    = "high" if (has_amt and has_ir) else "medium" if has_amt else "low"
    nr      = "TRUE" if conf == "low" else "FALSE"

    record_id = _make_id(country, "AidDataGCDF", year or "XXXX", used_ids)

    return {
        "record_id":           record_id,
        "source_url":          source_url,
        "source_type":         "research_dataset",
        "source_language":     "en",
        "country":             country,
        "buyer":               buyer,
        "vendor":              funder or "unclear",
        "vendor_chinese":      "TRUE",
        "vendor_nationality":  _vendor_nationality(funder or "unclear"),
        "event_type":          event_type,
        "deal_type":           deal_type,
        "tech_type":           tech_type,
        "dual_use_flag":       dual_use,
        "surveil_enablers":    "FALSE",
        "private_buyer":       "FALSE",
        "event_date":          f"{year}-01-01" if year else "",
        "date_basis":          "deal_date_stated",
        "financing_mentioned": financing_mentioned,
        "financing_terms_raw": financing_terms_raw,
        "evidence_snippet":    snippet,
        "confidence":          conf,
        "needs_review":        nr,
        "coding_method":       "author_coded",
        "source_dataset":      cfg["source_dataset"],
        "license":             cfg.get("license", "CC BY 4.0"),
        "source_origin":       "neutral_research",
    }


# Register mappers here as new datasets arrive
MAPPERS: dict = {
    "AIGS_Feldstein":   map_aigs_row,
    "AidData_GCDFv3":   map_aiddata_row,
    # "CSIS_ReconnectingAsia": map_csis_row,
    # "FreedomHouse_FOTN":     map_fotn_row,
    # "VDem":                  map_vdem_row,
}


# ---------------------------------------------------------------------------
# File loading
# ---------------------------------------------------------------------------
def load_file(cfg: dict) -> list[dict]:
    filepath = LAMPERT / cfg["file"]
    if not filepath.exists():
        print(f"  [!] File not found: {filepath.name} — skipping.")
        return []

    ft = cfg.get("file_type", "csv").lower()
    if ft == "csv":
        with open(filepath, newline="", encoding="utf-8-sig") as f:
            return list(csv.DictReader(f))

    if ft == "xlsx":
        if not HAS_OPENPYXL:
            print("  [!] openpyxl not installed. Run: pip3 install openpyxl")
            return []
        wb = openpyxl.load_workbook(filepath, read_only=True, data_only=True)
        ws = wb.active
        rows = list(ws.iter_rows(values_only=True))
        if not rows:
            return []
        headers = [str(h) if h is not None else "" for h in rows[0]]
        return [dict(zip(headers, r)) for r in rows[1:]]

    if ft == "numbers":
        if not HAS_NUMBERS:
            print("  [!] numbers-parser not installed. Run: pip3 install numbers-parser")
            return []
        print(f"  Opening Numbers file (may take 15-30s for large files)...")
        doc = numbers_parser.Document(str(filepath))
        sheet_idx = cfg.get("sheet_index", 0)
        sheet = doc.sheets[sheet_idx]
        table = sheet.tables[0]
        file_rows = list(table.rows(values_only=True))
        if not file_rows:
            return []
        headers = [str(h).strip() if h is not None else "" for h in file_rows[0]]
        return [dict(zip(headers, r)) for r in file_rows[1:] if any(c for c in r)]

    print(f"  [!] Unsupported file_type: {ft}")
    return []


# ---------------------------------------------------------------------------
# Per-dataset pipeline
# ---------------------------------------------------------------------------
def run_dataset(cfg: dict, used_ids: set, used_norm: set, dry_run: bool) -> list[dict]:
    sid = cfg["id"]
    print(f"\n{'='*60}")
    print(f"Dataset: {sid}")
    print(f"{'='*60}")

    if sid not in MAPPERS:
        print(f"  [!] No mapper defined for {sid}. Add map_{sid.lower()}_row() to load.py.")
        return []

    rows = load_file(cfg)
    print(f"  Source rows: {len(rows)}")

    mapper = MAPPERS[sid]
    new_records, skipped_filter, skipped_dedup = [], 0, 0

    for row in rows:
        record = mapper(row, cfg, used_ids)
        if record is None:
            skipped_filter += 1
            continue

        norm = record.get("evidence_snippet", "")[:55].lower().strip()
        if norm in used_norm:
            skipped_dedup += 1
            continue
        used_norm.add(norm)
        new_records.append(record)

    print(f"  Skipped (country / duplicate row in source): {skipped_filter}")
    print(f"  Skipped (already in CSV):                    {skipped_dedup}")
    print(f"  New records:                                 {len(new_records)}")
    return new_records


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
def append_to_csv(csv_path: Path, records: list):
    """Shared by collect.py and collect_from_hik.py so every writer uses the v1.4 schema."""
    exists = csv_path.exists()
    # Spreadsheet exports often omit the final newline; without one the first
    # appended record would be glued onto the last existing row.
    needs_newline = exists and csv_path.stat().st_size and not csv_path.read_bytes().endswith(b"\n")
    with open(csv_path, "a", newline="", encoding="utf-8") as f:
        if needs_newline:
            f.write("\r\n")
        writer = csv.DictWriter(f, fieldnames=FIELDNAMES, quoting=csv.QUOTE_ALL, extrasaction="ignore")
        if not exists:
            writer.writeheader()
        writer.writerows(records)
    print(f"\nAppended {len(records)} records → {csv_path.name}")


def print_dry_run(records: list):
    print(f"\n{'='*60}")
    print(f"DRY RUN — {len(records)} records (not written)")
    print(f"{'='*60}")
    for r in records:
        print(f"  {r['record_id']:35s} | {r['tech_type']:22s} | {r['vendor']:15s} | nr={r['needs_review']}")
        print(f"    {r['evidence_snippet'][:90]}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Author-Coded Dataset Loader (Codebook v1.4)")
    parser.add_argument("--source",       help="Load only this dataset ID")
    parser.add_argument("--dry-run",      action="store_true", help="Print records, do not write CSV")
    parser.add_argument("--migrate-only", action="store_true", help="Only migrate existing CSV to v1.3 schema")
    args = parser.parse_args()

    if not CONFIG_FILE.exists():
        sys.exit(f"Config not found: {CONFIG_FILE}")
    with open(CONFIG_FILE) as f:
        config = json.load(f)

    if not args.dry_run:
        migrate_csv(OUTPUT_CSV)

    if args.migrate_only:
        return

    datasets = config.get("datasets", [])
    if args.source:
        datasets = [d for d in datasets if d.get("id") == args.source]
        if not datasets:
            sys.exit(f"Dataset '{args.source}' not found in load_config.json.")

    used_ids, used_norm = load_existing(OUTPUT_CSV)
    print(f"Existing records in CSV: {len(used_ids)}")

    all_new = []
    for ds_cfg in datasets:
        if not ds_cfg.get("enabled", True):
            print(f"\nSkipping disabled dataset: {ds_cfg.get('id')}")
            continue
        records = run_dataset(ds_cfg, used_ids, used_norm, dry_run=args.dry_run)
        all_new.extend(records)

    if not all_new:
        print("\nNo new records found.")
        return

    if args.dry_run:
        print_dry_run(all_new)
    else:
        append_to_csv(OUTPUT_CSV, all_new)

    print(f"\nTotal new records: {len(all_new)}")


if __name__ == "__main__":
    main()
