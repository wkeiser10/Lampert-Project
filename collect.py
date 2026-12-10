#!/usr/bin/env python3
"""
Surveillance Procurement Extraction Pipeline — Codebook v1.4
Reads collect_config.json, queries each enabled source, encodes per codebook,
deduplicates against the SPE_Encoding CSV, appends new records.

Classification here is a keyword first pass; every record it writes still has
to clear the human validation gate (codebook, Ingestion path 2).

Usage:
    python collect.py                    # run all enabled sources
    python collect.py --source huawei_egypt   # run one source only
    python collect.py --dry-run          # print records without writing CSV
"""

import argparse
import csv
import html.parser
import json
import re
import sys
import time
from pathlib import Path

import requests

# v1.4 schema, nationality lookup and CSV writer live in load.py so all writers agree
from load import FIELDNAMES, OUTPUT_CSV, TOOLS, _ORIGIN_FROM_SOURCE_TYPE, _vendor_nationality, append_to_csv

# ---------------------------------------------------------------------------
# Paths
# ---------------------------------------------------------------------------
CONFIG_FILE = TOOLS / "collect_config.json"

# ---------------------------------------------------------------------------
# Controlled vocabularies — update here when codebook changes
# ---------------------------------------------------------------------------
BUYER_RULES = {
    "EGY": [
        (["mcit", "ministry of communications", "ministry of comms", "telecom minister", "amr talaat", "yasmine fahmy"], "MCIT"),
        (["itida", "information technology industry development"], "ITIDA"),
        (["telecom egypt", "te data", "te.eg"], "Telecom Egypt"),
        (["acud", "new administrative capital", "new admin capital", "administrative capital urban"], "ACUD"),
        (["ministry of interior egypt", "egyptian ministry of interior", "interior ministry egypt"], "Ministry of Interior"),
        (["ministry of health", "mohp", "health population egypt"], "Ministry of Health and Population (EGY)"),
        (["ministry of electricity", "renewable energy minister", "electricity minister egypt"], "Ministry of Electricity and Renewable Energy (EGY)"),
        (["bibliotheca alexandrina", "alexandria library"], "Bibliotheca Alexandrina"),
        (["cairo university", "ain shams", "nile university"], "Egyptian University (private)"),
        (["talaat moustafa", "tmg", "madinaty"], "Talaat Moustafa Group (private)"),
        (["cira", "canadian international college"], "CIRA Education (private)"),
        (["cairo airport", "egypt air", "egyptair"], "EgyptAir / Cairo Airport (semi-gov)"),
    ],
    "ARE": [
        (["tdra", "telecommunications and digital government regulatory", "tra uae"], "TDRA"),
        (["smart dubai", "dubai smart city", "dubai future foundation"], "Smart Dubai"),
        (["abu dhabi digital authority", "adda", "adid"], "Abu Dhabi Digital Authority"),
        (["dubai police", "oyoon"], "Dubai Police"),
        (["abu dhabi police"], "Abu Dhabi Police"),
        (["ministry of interior", "uae moi", "moi uae"], "Ministry of Interior"),
        (["etisalat", "e& ", "emirates integrated", "emirates telecom"], "Etisalat/e& (private)"),
        (["du telecom", "du mobile"], "du Telecom (private)"),
        (["utt", "united telecom", "ubiquitous telecom"], "UTT (private)"),
        (["emaar"], "Emaar (private)"),
        (["mubadala", "adq", "g42"], "G42 / Abu Dhabi Gov-Tech (semi-gov)"),
    ],
    "MAR": [
        (["oncf", "office national des chemins de fer", "railway morocco", "rail maroc"], "ONCF"),
        (["anrt", "agence nationale de réglementation des télécommunications", "telecom regulator morocco"], "ANRT"),
        (["add", "agence de développement du digital", "digital development agency morocco", "agence du digital"], "ADD"),
        (["dgsn", "direction générale de la sûreté nationale", "national police morocco", "sûreté nationale"], "DGSN"),
        (["dgi", "direction générale des impôts", "tax authority morocco", "moroccan tax", "impôts maroc"], "DGI"),
        (["ministry of interior morocco", "ministère de l'intérieur maroc", "interior morocco"], "Ministry of Interior"),
        (["maroc telecom", "iam", "itissalat al-maghrib"], "Maroc Telecom (private)"),
        (["inwi"], "Inwi (private)"),
        (["offppt", "ofppt"], "OFPPT (semi-gov)"),
    ],
}

KNOWN_PRIVATE_BUYERS = {
    "Talaat Moustafa Group (private)",
    "CIRA Education (private)",
    "Egyptian University (private)",
    "Etisalat/e& (private)",
    "du Telecom (private)",
    "UTT (private)",
    "Emaar (private)",
    "Maroc Telecom (private)",
    "Inwi (private)",
}

TECH_RULES = [
    (["safe city", "smart city", "command center", "command centre", "city brain", "urban safety",
      "cctv network", "surveillance network", "video surveillance network", "surveillance camera",
      "public safety platform", "intelligent video", "security camera"], "safe_city"),
    (["facial recognition", "face recognition", "biometric", "face id",
      "facial id", "face detection", "person identification"], "facial_recognition"),
    (["smart policing", "predictive policing", "crime analytics",
      "law enforcement analytics", "police analytics"], "smart_policing"),
    (["social media monitoring", "social media surveillance",
      "internet monitoring", "online monitoring", "netizens"], "social_media_surveillance"),
    (["5g", "backbone", "data center", "data centre", "cloud", "ict infrastructure",
      "fiber", "fibre", "network infrastructure", "submarine cable",
      "openlab", "open lab", "idc", "hpc", "campus network", "smart campus",
      "digital twin", "enterprise network", "wifi", "wan", "sd-wan", "noc"], "telecom_dual_use"),
]

DEAL_TYPE_RULES = [
    (["facial recognition", "safe city", "smart city", "cctv", "surveillance", "monitoring",
      "policing", "security camera", "command center", "smart policing",
      "video analytics", "public safety platform"], "surveillance"),
    (["5g", "backbone", "data center", "data centre", "cloud", "fiber", "fibre",
      "submarine cable", "openlab", "ict", "campus network",
      "hpc", "high performance computing", "enterprise network", "wifi", "wan"], "infrastructure"),
    (["loan", "financing", "credit line", "concessional", "grant", "fund",
      "china development bank", "exim bank", "policy bank"], "financing"),
]

EVENT_TYPE_RULES = [
    (["deployed", "deployment", "launched", "launch", "gone live", "installed",
      "installation", "implemented", "implementation", "operational",
      "put into service", "went live", "rolled out"], "deployment"),
    (["delivered", "delivery", "handed over", "handover", "commissioned",
      "accepted", "acceptance"], "delivery"),
    (["awarded", "award", "selected", "chosen", "contract signed", "contract awarded",
      "procured", "tender won", "bid won", "selected as"], "contract_award"),
    (["signed", "sign", "mou", "memorandum of understanding", "agreement signed",
      "cooperation agreement", "framework agreement", "strategic agreement"], "mou"),
    (["loan disbursed", "loan signed", "credit facility", "financing agreement",
      "funded by", "financed by", "china development bank", "exim bank"], "financing"),
    (["cooperation", "partnership", "collaborate", "collaboration", "strategic partner",
      "visit", "met with", "meeting", "forum", "summit", "conference", "expo",
      "discussed", "welcomed", "committed to", "plans to", "intends to",
      "will work", "explore", "exploring", "looking forward"], "announcement_only"),
    # academic_report is set directly by load.py for author_coded rows; not inferred from text
]

DUAL_USE_RULES = [
    (["facial recognition", "face recognition", "biometric", "safe city", "smart city", "cctv",
      "surveillance camera", "command center", "social media monitor",
      "public safety platform", "identification", "person identification",
      "smart policing", "law enforcement", "tracking", "monitoring citizens"], "clearly_repressive"),
    (["5g", "data center", "cloud", "iot", "smart campus",
      "fiber", "backbone", "openlab", "hpc", "digital twin", "enterprise",
      "campus network", "healthcare", "education", "hospital", "university"], "dual_use"),
    (["training center", "certification", "partner program",
      "ecosystem", "developer", "openlab only", "research"], "civilian"),
]

PROCUREMENT_KEYWORDS = [
    "contract", "deploy", "install", "mou", "agreement", "memorandum",
    "award", "procure", "tender", "bid", "signed",
    "surveillance", "safe city", "smart city", "public safety",
    "facial recognition", "face recognition", "biometric",
    "cctv", "camera", "monitoring", "tracking", "social media monitoring",
    "smart policing", "predictive policing", "command center", "command centre",
    "city brain", "video analytics", "security platform",
    "financing", "loan", "delivered", "deployed", "commissioned",
    "selected", "contract awarded", "operational",
    # infrastructure procurement
    "5g", "4g", "lte", "fiber", "fibre", "pon", "ftth", "fttx",
    "backbone", "broadband", "submarine cable",
    "data center", "data centre", "digital infrastructure",
    "ict infrastructure", "network infrastructure",
    "trial", "pilot deployment", "digital transformation",
]

EXCLUDE_KEYWORDS = [
    "career", "job opening", "vacancy", "apply now", "hiring",
    "press contact", "media inquiry", "cookie policy", "privacy policy",
    "terms of service", "site map", "newsletter", "subscribe",
    "404", "page not found",
]

FINANCING_KEYWORDS = [
    "loan", "credit", "financing", "financed", "concessional",
    "grant", "funded", "china development bank", "exim bank",
    "policy bank", "bri", "belt and road",
]

SURVEIL_ENABLER_KEYWORDS = [
    "ups", "uninterruptible power", "power supply", "generator",
    "cooling", "rack", "cabinet", "power backup",
]

# ---------------------------------------------------------------------------
# HTML text extractor
# ---------------------------------------------------------------------------
class _TextExtractor(html.parser.HTMLParser):
    SKIP = {"script", "style", "nav", "header", "footer", "aside", "noscript", "meta", "link"}

    def __init__(self):
        super().__init__()
        self._chunks = []
        self._depth = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self._depth += 1

    def handle_endtag(self, tag):
        if tag in self.SKIP and self._depth > 0:
            self._depth -= 1

    def handle_data(self, data):
        if self._depth == 0:
            t = data.strip()
            if t:
                self._chunks.append(t)

    def result(self):
        return " ".join(self._chunks)


def extract_text(html_content: str) -> str:
    p = _TextExtractor()
    try:
        p.feed(html_content)
    except Exception:
        pass
    return p.result()


# ---------------------------------------------------------------------------
# Classification helpers
# ---------------------------------------------------------------------------
def _classify(rules, text: str, title: str = "", window: int = 5000) -> str:
    corpus = (title + " " + text[:window]).lower()
    for keywords, result in rules:
        if any(k in corpus for k in keywords):
            return result
    return "unclear"


_BUYER_ENTITY_RE = re.compile(
    r'\b((?:Ministry|Minister|Authority|Agency|Directorate|Department|Office|Bureau|'
    r'Commission|Council|Administration|Regulatory|General Directorate|Direction|'
    r'Agence|Ministère|Autorité|Direcci[oó]n|Secretar[ií]a)[^.,()\n]{3,60})',
    re.IGNORECASE
)

def classify_buyer(country: str, text: str, title: str = "") -> str:
    rules = BUYER_RULES.get(country, [])
    result = _classify(rules, text, title)
    if result != "unclear":
        return result
    corpus = (title + " " + text[:3000])
    m = _BUYER_ENTITY_RE.search(corpus)
    if m:
        return m.group(1).strip()[:80]
    return "unclear"


def classify_tech(text: str, title: str = "") -> str:
    return _classify(TECH_RULES, text, title)


def classify_deal_type(text: str, title: str = "") -> str:
    return _classify(DEAL_TYPE_RULES, text, title)


def classify_event_type(text: str, title: str = "") -> str:
    return _classify(EVENT_TYPE_RULES, text, title)


def classify_dual_use(text: str, title: str = "") -> str:
    return _classify(DUAL_USE_RULES, text, title)


def is_procurement_relevant(title: str, snippet: str = "") -> bool:
    corpus = ((title or "") + " " + (snippet or "")).lower()
    if any(ex in corpus for ex in EXCLUDE_KEYWORDS):
        return False
    return any(kw in corpus for kw in PROCUREMENT_KEYWORDS)


def extract_year_from_url(url: str):
    m = re.search(r"/(20\d\d)[-/]", url)
    return m.group(1) if m else None


def compute_confidence(buyer, event_type, tech_type, dual_use_flag) -> str:
    resolved = sum([
        buyer != "unclear",
        event_type not in ("unclear",),
        tech_type != "unclear",
        dual_use_flag != "unclear",
    ])
    if resolved == 4:
        return "high"
    if resolved >= 2:
        return "medium"
    return "low"


def compute_needs_review(event_type: str, confidence: str) -> str:
    return "TRUE" if (event_type == "unclear" or confidence == "low") else "FALSE"


def find_financing_snippet(text: str) -> str:
    for sent in re.split(r"[.!?]", text[:6000]):
        if any(k in sent.lower() for k in FINANCING_KEYWORDS):
            return sent.strip()[:300]
    return ""


# ---------------------------------------------------------------------------
# HTTP helpers
# ---------------------------------------------------------------------------
def _get_nested(obj, path: list):
    for key in path:
        if isinstance(obj, dict):
            obj = obj.get(key, {} if key != path[-1] else [])
        else:
            return []
    return obj


def paginate_post(source_cfg: dict, session: requests.Session) -> list:
    url = source_cfg["url"]
    headers = source_cfg.get("headers", {})
    payload_base = source_cfg["payload"]
    pag = source_cfg.get("pagination", {})
    page_size = pag.get("size", 50)
    page_param = pag.get("page_param", "pageNum")
    size_param = pag.get("size_param", "pageSize")
    results_path = source_cfg["response"]["results_path"]
    total_path = source_cfg["response"].get("total_path")

    all_results, page = [], 1
    while True:
        payload = json.loads(json.dumps(payload_base))
        payload[page_param] = page
        payload[size_param] = page_size
        try:
            resp = session.post(url, headers=headers, json=payload, timeout=30)
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            print(f"  [!] Page {page} failed: {e}")
            break

        results = _get_nested(data, results_path)
        if not results:
            break
        all_results.extend(results)
        print(f"  Page {page}: +{len(results)} (total {len(all_results)})")

        if total_path:
            total = _get_nested(data, total_path)
            if isinstance(total, int) and len(all_results) >= total:
                break
        if len(results) < page_size:
            break
        page += 1
        time.sleep(0.4)

    return all_results


def paginate_get(source_cfg: dict, session: requests.Session) -> list:
    url = source_cfg["url"]
    headers = source_cfg.get("headers", {})
    params_base = dict(source_cfg.get("params", {}))
    pag = source_cfg.get("pagination", {})
    page_size = pag.get("size", 20)
    offset_based = pag.get("offset_based", False)
    rf = source_cfg["response"]
    results_path = rf["results_path"]
    next_page_path = rf.get("next_page_path")
    cookies = source_cfg.get("cookies", {})

    if offset_based:
        start_param = pag.get("start_param", "start")
        cursor = pag.get("start", 0)
    else:
        page_param = pag.get("page_param", "page")
        cursor = pag.get("start", 1)

    all_results = []
    while True:
        params = dict(params_base)
        if offset_based:
            params[start_param] = cursor
        else:
            params[page_param] = cursor

        try:
            resp = session.get(url, headers=headers, params=params,
                               cookies=cookies or None, timeout=30)
            resp.raise_for_status()
            data = resp.json()
        except Exception as e:
            label = f"start={cursor}" if offset_based else f"page={cursor}"
            print(f"  [!] {label} failed: {e}")
            break

        results = _get_nested(data, results_path)
        if not results:
            break
        all_results.extend(results)
        label = f"start={cursor}" if offset_based else f"page={cursor}"
        print(f"  {label}: +{len(results)} (total {len(all_results)})")

        if next_page_path:
            has_next = _get_nested(data, next_page_path)
            if not has_next:
                break

        if len(results) < page_size:
            break

        cursor = cursor + page_size if offset_based else cursor + 1
        time.sleep(0.4)

    return all_results


def fetch_page_text(url: str, session: requests.Session) -> str:
    try:
        resp = session.get(url, timeout=20)
        resp.raise_for_status()
        return extract_text(resp.text)
    except Exception as e:
        print(f"  [!] Fetch failed {url[:60]}: {e}")
        return ""


# ---------------------------------------------------------------------------
# Encoding
# ---------------------------------------------------------------------------
def encode_result(result: dict, source_cfg: dict, page_text: str, used_ids: set) -> dict:
    country = source_cfg["country"]
    vendor = source_cfg["vendor"]
    vendor_chinese = source_cfg.get("vendor_chinese", False)
    source_type = source_cfg.get("source_type", "vendor")
    source_language = source_cfg.get("source_language", "en")

    rf = source_cfg["response"]
    title = result.get(rf.get("title_field", "title"), "") or ""
    url = result.get(rf.get("url_field", "url"), "") or ""
    snippet = result.get(rf.get("snippet_field", "summary"), "") or ""
    release_time = result.get(rf.get("date_field", "releaseTime"), "") or ""

    if "<" in title:
        title = extract_text(title)
    if "<" in snippet:
        snippet = extract_text(snippet)

    text = page_text if page_text else snippet

    buyer = classify_buyer(country, text, title)
    event_type = classify_event_type(text, title)
    default_et = source_cfg.get("default_event_type", "")
    if event_type == "unclear" and default_et:
        event_type = default_et
    tech_type = classify_tech(text, title)
    deal_type = classify_deal_type(text, title)
    dual_use_flag = classify_dual_use(text, title)

    # Date resolution (Ruling 2)
    url_year = extract_year_from_url(url)
    release_date = release_time[:10] if len(release_time) >= 10 else release_time
    if event_type == "product_listing":
        event_date  = release_date or ""
        date_basis  = "product_catalog"
    elif url_year and (not release_date or release_date[:4] != url_year):
        event_date = f"{url_year}-01-01"
        date_basis = "estimated"
    elif release_date:
        event_date = release_date
        date_basis = "release_date_fallback"
    else:
        event_date = ""
        date_basis = "estimated"

    corpus_low = (title + " " + text[:4000]).lower()

    surveil_enablers = (
        "TRUE"
        if any(k in corpus_low for k in SURVEIL_ENABLER_KEYWORDS)
        and tech_type in ("safe_city", "facial_recognition")
        else "FALSE"
    )

    private_buyer = "TRUE" if buyer in KNOWN_PRIVATE_BUYERS else "FALSE"

    financing_mentioned = "TRUE" if any(k in corpus_low for k in FINANCING_KEYWORDS) else "FALSE"
    financing_terms_raw = find_financing_snippet(text) if financing_mentioned == "TRUE" else ""

    evidence_snippet = (snippet or text[:500])[:500]

    confidence = compute_confidence(buyer, event_type, tech_type, dual_use_flag)
    needs_review = compute_needs_review(event_type, confidence)

    # Record ID
    date_str = event_date.replace("-", "")[:8] if event_date else "XXXXXXXX"
    base_id = f"{country}_{vendor}_{date_str}"
    n = 1
    record_id = f"{base_id}_{n:02d}"
    while record_id in used_ids:
        n += 1
        record_id = f"{base_id}_{n:02d}"
    used_ids.add(record_id)

    if source_type == "vendor":
        source_origin = "chinese_vendor" if vendor_chinese else "rival_vendor"
    else:
        source_origin = _ORIGIN_FROM_SOURCE_TYPE.get(source_type, "")

    return {
        "record_id": record_id,
        "source_url": url,
        "source_type": source_type,
        "source_language": source_language,
        "country": country,
        "buyer": buyer,
        "vendor": vendor,
        "vendor_chinese": "TRUE" if vendor_chinese else "FALSE",
        "vendor_nationality": _vendor_nationality(vendor),
        "event_type": event_type,
        "deal_type": deal_type,
        "tech_type": tech_type,
        "dual_use_flag": dual_use_flag,
        "surveil_enablers": surveil_enablers,
        "private_buyer": private_buyer,
        "event_date": event_date,
        "date_basis": date_basis,
        "financing_mentioned": financing_mentioned,
        "financing_terms_raw": financing_terms_raw,
        "evidence_snippet": evidence_snippet,
        "confidence": confidence,
        "needs_review": needs_review,
        "coding_method": "llm_extracted",
        "source_dataset": "",
        "license": "",
        "source_origin": source_origin,
    }


# ---------------------------------------------------------------------------
# Deduplication
# ---------------------------------------------------------------------------
def load_existing(csv_path: Path) -> tuple[set, set]:
    """Returns (existing_record_ids, existing_urls)."""
    used_ids, used_urls = set(), set()
    if not csv_path.exists():
        return used_ids, used_urls
    with open(csv_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            used_ids.add(row.get("record_id", ""))
            used_urls.add(row.get("source_url", "").strip().lower())
    return used_ids, used_urls


# ---------------------------------------------------------------------------
# URL-list source (no search API — paste URLs directly into config)
# ---------------------------------------------------------------------------
def _run_url_list(source_cfg: dict, session: requests.Session,
                  used_ids: set, used_urls: set, dry_run: bool) -> list:
    urls = source_cfg.get("urls", [])
    default_et = source_cfg.get("default_event_type", "")
    print(f"  URLs in list: {len(urls)}")

    new_records, seen_norm = [], set()
    for url in urls:
        url = url.strip()
        norm_url = url.lower()
        if norm_url in used_urls or norm_url in seen_norm:
            print(f"  [skip-dup] {url[:70]}")
            continue
        seen_norm.add(norm_url)

        page_text = "" if dry_run else fetch_page_text(url, session)
        if not dry_run:
            time.sleep(0.4)

        title = url.split("/")[-2].replace("-", " ").title() if "/" in url else url
        snippet = page_text[:300] if page_text else ""

        if not is_procurement_relevant(title, snippet) and not default_et:
            print(f"  [skip-irrel] {url[:70]}")
            continue

        print(f"  → {url[:80]}")
        # Build a synthetic result dict so encode_result works unchanged
        item = {"title": title, "url": url, "description": snippet,
                "releaseTime": ""}
        cfg = dict(source_cfg)
        cfg.setdefault("response", {"title_field": "title", "url_field": "url",
                                    "date_field": "releaseTime", "snippet_field": "description"})
        record = encode_result(item, cfg, page_text, used_ids)
        # Apply default_event_type if classification returned unclear
        if default_et and record["event_type"] == "unclear":
            record["event_type"] = default_et
            record["date_basis"] = "product_catalog" if default_et == "product_listing" else record["date_basis"]
        new_records.append(record)

    print(f"\n  New records: {len(new_records)}")
    return new_records


# ---------------------------------------------------------------------------
# Per-source pipeline
# ---------------------------------------------------------------------------
def run_source(source_cfg: dict, session: requests.Session,
               used_ids: set, used_urls: set, dry_run: bool) -> list:
    sid = source_cfg["id"]
    print(f"\n{'='*60}")
    print(f"Source: {sid}  ({source_cfg['country']} / {source_cfg['vendor']})")
    print(f"{'='*60}")

    method = source_cfg.get("method", "POST").upper()

    # url_list sources: static list of URLs, no API needed
    if method == "URL_LIST":
        return _run_url_list(source_cfg, session, used_ids, used_urls, dry_run)

    raw = paginate_post(source_cfg, session) if method == "POST" else paginate_get(source_cfg, session)
    print(f"  Raw results fetched: {len(raw)}")

    rf = source_cfg["response"]
    title_f = rf.get("title_field", "title")
    url_f = rf.get("url_field", "url")
    snippet_f = rf.get("snippet_field", "summary")

    new_records = []
    seen_norm = set()

    for item in raw:
        title = item.get(title_f, "")
        url = item.get(url_f, "")
        snippet = item.get(snippet_f, "")

        norm_url = url.strip().lower()
        norm_title = title.strip().lower()[:55]

        if norm_url in used_urls or norm_url in seen_norm:
            continue
        if norm_title in seen_norm:
            continue
        if not is_procurement_relevant(title, snippet):
            continue

        seen_norm.add(norm_url)
        seen_norm.add(norm_title)

        print(f"  → {title[:70]}")
        page_text = "" if dry_run else fetch_page_text(url, session)
        if not dry_run:
            time.sleep(0.3)

        record = encode_result(item, source_cfg, page_text, used_ids)
        new_records.append(record)

    print(f"\n  New records: {len(new_records)}")
    return new_records


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
def print_dry_run(records: list):
    print(f"\n{'='*60}")
    print(f"DRY RUN — {len(records)} records (not written)")
    print(f"{'='*60}")
    for r in records:
        print(f"  {r['record_id']} | {r['event_type']} | {r['tech_type']} | {r['buyer'][:40]}")
        print(f"    {r['source_url'][:80]}")


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------
def main():
    parser = argparse.ArgumentParser(description="Surveillance Procurement Extraction Pipeline")
    parser.add_argument("--source", help="Run only this source ID")
    parser.add_argument("--dry-run", action="store_true", help="Print records, do not write CSV")
    args = parser.parse_args()

    if not CONFIG_FILE.exists():
        sys.exit(f"Config not found: {CONFIG_FILE}")

    with open(CONFIG_FILE) as f:
        config = json.load(f)

    sources = config.get("sources", [])
    if args.source:
        sources = [s for s in sources if s.get("id") == args.source]
        if not sources:
            sys.exit(f"Source '{args.source}' not found in config.")

    used_ids, used_urls = load_existing(OUTPUT_CSV)
    print(f"Existing records in CSV: {len(used_ids)}")

    session = requests.Session()
    session.headers.update({
        "User-Agent": "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
                      "AppleWebKit/537.36 (KHTML, like Gecko) "
                      "Chrome/136.0.0.0 Safari/537.36"
    })

    all_new = []
    for src in sources:
        if not src.get("enabled", True):
            print(f"\nSkipping disabled source: {src.get('id')}")
            continue
        records = run_source(src, session, used_ids, used_urls, dry_run=args.dry_run)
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
