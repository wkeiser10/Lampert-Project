---
title: extraction_codebook.md

---

# Surveillance Procurement Extraction Codebook

**Version:** 1.4
**Purpose:** Defines the structured fields extracted from every press release / announcement ingested by the scraping pipeline. This file is the contract: scrapers, the LLM extraction prompt, validation, and the merge onto AidData / AIGS all reference it. DO NOT READ / WRITE INTO THE AIGS CSV IN THE FOLDER. ENTER RECORDS ANALYZED BY THIS CODEBOOK INTO THE EXISTING CSV NAMED SPE_Encoding. If there is not a CSV with this name create one and save the record to it.

---

## Unit of analysis

One record = **one procurement event** described in one source document.
A "procurement event" = a stated transaction, agreement, MoU, contract award, deployment, or delivery in which a vendor provides technology, infrastructure, or financing to a government buyer.

- One press release MAY contain multiple events (e.g. an infrastructure deal AND a surveillance component) → emit multiple records, each with the shared `source_url`.
- A vague statement of "cooperation" with no specific transaction → `event_type = announcement_only`, still captured but flagged.

---

## Fields

### Core identification
| field | type | description |
|---|---|---|
| `record_id` | string | Unique ID. Suggested form: `{country}_{vendor}_{YYYYMMDD}_{nn}`. |
| `source_url` | string | Exact URL the record was extracted from. |
| `source_type` | enum | One of: `vendor`, `buyer_gov`, `chinese_state`, `press`, `ngo_thinktank`, `research_dataset`, `other`. Use `research_dataset` for all `author_coded` records originating from structured academic or policy datasets (AIGS, AidData, V-Dem, Freedom House, CSIS). |
| `source_language` | enum | `ar`, `fr`, `en`, `zh`, `other`. |
| `country` | enum | `EGY`, `ARE`, `MAR` (extend if cases change). ISO-3 to match panel key. |

### The transaction
| field | type | description |
|---|---|---|
| `buyer` | controlled | Canonical government-entity name (see Controlled Vocab below). |
| `vendor` | controlled | Canonical vendor name (see Controlled Vocab below). |
| `vendor_chinese` | boolean | TRUE if vendor is a PRC-domiciled firm. |
| `vendor_nationality` | enum | ISO-3166 alpha-3 code of vendor's home country. Use `CHN` (PRC state/commercial), `ISR`, `USA`, `FRA`, `GBR`, `DEU`, `ITA`, `CAN`, `ARE`, `FIN`, `PRT`, `SWE`, `ESP`, `TWN`, `EGY`, `MAR` (the last two for domestic vendors). Use `MIX` for multi-vendor records, `WES` for western vendor not yet identified to country, `unclear` when unknown. Load-bearing for H3 (hedging by supplier bloc). |
| `event_type` | enum | `mou`, `contract_award`, `deployment`, `delivery`, `financing`, `announcement_only`, `academic_report`, `product_listing`. |
| `deal_type` | enum | `infrastructure`, `surveillance`, `financing`, `mixed`, `unclear`. Sorts the record onto the H1 infrastructure timeline vs. the DV. `other` is used only for AidData rows in non-infrastructure sectors (see AidData mapping below). |
| `tech_type` | controlled | Feldstein category — see Controlled Vocab. Use `unclear` rather than guessing. |
| `dual_use_flag` | enum | `clearly_repressive`, `dual_use`, `civilian`, `unclear`. `not_surveillance` is used only for AidData rows outside the COMMUNICATIONS sector (see AidData mapping below). |
| `surveil_enablers` | boolean | TRUE when the source explicitly describes the product as powering or enabling surveillance infrastructure (e.g. a UPS supplying CCTV or facial-recognition processing). |
| `private_buyer` | boolean | TRUE when the direct contractual buyer is a private firm, not a government entity. Informational only — does NOT trigger `needs_review`. Captures B2B-to-integrator deals so they can be filtered at the merge stage without being flagged as errors. |

### Time (load-bearing for H1)
| field | type | description |
|---|---|---|
| `event_date` | date (YYYY-MM-DD) | The date used for the timeline. |
| `date_basis` | enum | `signing_stated`, `deal_date_stated`, `release_date_fallback`, `estimated`, `product_catalog`. 

### Financing (load-bearing for H2)
| field | type | description |
|---|---|---|
| `financing_mentioned` | boolean | Does the source mention how the deal is paid for? |
| `financing_terms_raw` | string | Verbatim snippet describing terms (loan, grant, concessional, cash, vendor financing). Leave structured coding to a later merge with AidData. |

### Audit & quality
| field | type | description |
|---|---|---|
| `evidence_snippet` | string | The verbatim sentence(s) the extraction was based on. Required |
| `confidence` | enum | `high`, `medium`, `low`. Reflects how many core fields (buyer, event_type, tech_type, dual_use_flag) were resolved from the source text. `high` = all four resolved; `medium` = two or three; `low` = zero or one. Exception: `AidData_GCDFv3` rows are scored on financial-data completeness instead (`high` = amount and interest rate present; `medium` = amount only; `low` = neither), since AidData does not code the four core fields. For `llm_extracted` rows the value reflects the researcher's final judgment at the validation gate and may differ from the field count. |
| `needs_review` | boolean | TRUE **only** when the record requires researcher intervention before it can be used in analysis. Fire on: (1) `event_type = unclear` — transaction type cannot be determined; (2) `confidence = low` — fewer than two fields resolved; (3) a multi-event split record where shared context may have been mis-assigned; (4) a hard ruling call the researcher must make (dual-use line, MoU vs. contract_award ambiguity, or a buyer that appears unlisted in the controlled vocab and needs a new canonical name). **Do NOT fire for:** `event_type = announcement_only` (correctly coded per Ruling 3, no action needed); `private_buyer = TRUE` (informational, not an error — use the `private_buyer` field instead); `buyer = unclear` when `event_type` and `tech_type` are both resolved (an informational gap, not a blocker). |

### Provenance
| field | type | description |
|---|---|---|
| `coding_method` | enum | How the record entered the database. `author_coded` — originates from a structured research dataset already coded by its authors (AIGS/Feldstein, AidData, V-Dem, Freedom House, CSIS); no LLM extraction is applied and no extraction-step fields need to be inferred. `llm_extracted` — derived from an unstructured source document through an LLM extraction step followed by a human validation gate. Every record must carry exactly one value; there is no middle ground. |
| `source_dataset` | string | For `author_coded` records: the canonical dataset name from the Loaded Datasets vocabulary below. Empty for `llm_extracted` records. |
| `license` | string | Attribution and license terms for the originating dataset. Required for `author_coded` records; empty for `llm_extracted` records (licensing governed by the underlying source document, recorded in `source_url`). |
| `source_origin` | enum | Analytical perspective/bias of the source — distinct from `source_type`, which classifies the publisher entity. `chinese_vendor` — PRC-domiciled vendor content (press releases, case studies) or Chinese state media promoting PRC technology; `rival_vendor` — non-PRC vendor content (press releases, case studies); `neutral_research` — structured research datasets produced by independent research institutions (AIGS, AidData, V-Dem, Freedom House, CSIS); `govt_tender` — official procurement notices issued by buyer-country governments; `press` — independent journalism or wire services; `ngo` — civil-society or NGO reports. All `author_coded` records must carry `neutral_research`. |

---

## Controlled vocabularies

### Vendors (canonical → aliases to resolve)
Resolve every surface form to ONE canonical name, or counts fragment.

- **Huawei** ← Huawei Technologies, 华为
- **Hikvision** ← Hangzhou Hikvision, 海康威视
- **Dahua** ← Dahua Technology, 大华
- **ZTE** ← 中兴
- **Uniview** ← Zhejiang Uniview, 宇视
- *(rivals, for the relative-share DV)* **Thales**, **NSO Group**, **Honeywell**, **Nokia**, **Ericsson**, **Nice Systems**, **AnyVision/Oosto**
- **other_chinese** / **other_western** / **other** for unlisted firms (capture raw name in snippet)
- local systems integrators or resellers should be marked under their original provider's name

### Buyers (canonical government entities / vendors who implement gov. programs — match panel key)
- **EGY:** MCIT, Telecom Egypt, ACUD, Ministry of Interior, ITIDA, National Research Centre (NRC)
- **ARE:** TDRA, Smart Dubai, Abu Dhabi Digital Authority (ADDA), Dubai Police, Abu Dhabi Police, Ministry of Interior, DIFC Authority, Ankabut, Ministry of Education (UAE)
- **MAR:** ANRT, ADD, DGSN, DGI, ONCF, Ministry of Digital Transition (MAR)

**Buyer capture rule (v1.4):** Record any identifiable government or government-affiliated entity even if it is not listed above. Use the entity's full official title; do not return `unclear` when the buyer can be named from the source text. Semi-governmental and state-owned entities (ADNOC/ADMA-OPCO, EgyptAir, Maroc Telecom) should be recorded with a parenthetical `(state-owned)` or `(private)` suffix so they can be filtered at merge. If a private integrator is implementing a government program, record both: `Integrator Name (private integrator); Ministry Name`.


### Technology type (Feldstein — DO NOT invent categories)
- `safe_city` — integrated urban monitoring / command-center platforms, **including smart city platforms** (any integrated city-level digital infrastructure described as enabling public safety, crowd management, traffic monitoring, or urban command functions)
- `facial_recognition` — biometric ID systems
- `smart_policing` — predictive/analytic policing tools
- `social_media_surveillance` — monitoring/scraping of online speech
- `telecom_dual_use` — 5G/backbone/data-center infrastructure that is NOT itself a surveillance product but is the substrate. Smart campus, smart airport, and smart port deployments belong here unless the source explicitly describes a surveillance or public-safety command function.
- `unclear` — insufficient detail to classify (USE THIS, don't guess)

**AidData mapping (`load.py`):** AidData GCDFv3 rows are author-coded by sector, not by Feldstein category, so `load.py` maps each AidData `Sector Name` to a sector-level `tech_type`: `energy_infrastructure`, `transport_infrastructure`, `construction_infrastructure`, `utility_infrastructure`, `governance_infrastructure`, `social_infrastructure`, `financial_services`, `business_services`, `multi_sector`, `infrastructure`, `budget_support`, `health`, `education`, `agriculture`, `trade`, `humanitarian`; COMMUNICATIONS maps to `telecom_dual_use`. These values appear only on `source_dataset = AidData_GCDFv3` rows and are not Feldstein categories; filter on `source_dataset` before any analysis that assumes the Feldstein vocabulary.

**Classification rule (v1.4):** "Smart city" without further qualification → `safe_city`. The distinction is substrate only (5G tower, data center) vs. platform (city-level command center, traffic/crowd analytics, public safety integration) — if in doubt and the source mentions city-level monitoring or public safety, code `safe_city`.

### Loaded datasets (canonical names for `source_dataset` field)
For every `author_coded` record, `source_dataset` must exactly match one of the canonical names below so that merge and join logic can operate deterministically.

| canonical name | full citation | license / terms |
|---|---|---|
| `AIGS_Feldstein` | Feldstein, Steven. "The Global Expansion of AI Surveillance." Carnegie Endowment for International Peace, 2019. | Carnegie public report — cite on use; no commercial restriction stated. |
| `AidData_GCDFv3` | AidData. "Global Chinese Development Finance Dataset, Version 3.0." William & Mary, 2023. | CC BY 4.0 |
| `VDem` | V-Dem Institute. "V-Dem Dataset" (version as used). University of Gothenburg, annual. | CC BY 4.0 |
| `FreedomHouse_FOTN` | Freedom House. "Freedom on the Net." Annual country reports. | Freedom House terms — non-commercial research use; cite on use. |
| `CSIS_ReconnectingAsia` | CSIS. "Reconnecting Asia." Online infrastructure database. | CSIS terms — cite on use. |

---

## Operational rulings

### Ruling 7 — product_listing event type
Use `event_type = product_listing` when a vendor's product catalog or product specification page explicitly names a country as a supported market for a surveillance-relevant product, but no specific deal date, buyer, or transaction is documented. This captures **market presence evidence** — the vendor actively sells this product in this country — without asserting a procurement event occurred.

Rules for product_listing records:
- `buyer` = `unclear` (no named government entity in a product spec page)
- `event_date` = page index date if available; otherwise blank
- `date_basis` = `product_catalog`
- `needs_review` = `FALSE` — this is correctly classified and should be excluded from procurement counts at the merge stage, similar to `announcement_only`
- `confidence` is computed normally from resolved fields; buyer=unclear is expected and does not alone trigger `needs_review`
- Do NOT use `product_listing` for press releases or case studies that describe an actual deployment — those are `deployment` or `contract_award` even if the date is imprecise

Product listing records are **excluded from H1 procurement timeline counts** but are retained as corroborating market-presence evidence when cross-referencing with deployment records from the same country.

### Ruling 5 — academic_report event type
Use `event_type = academic_report` when the source is an `author_coded` structured dataset (AIGS, AidData, etc.) and the original dataset does not encode a specific transaction type, but the record documents a confirmed surveillance procurement or deployment that the dataset's authors have verified. This is distinct from `announcement_only` (which is used for primary-source vague cooperation statements). `academic_report` records should have `needs_review = FALSE` provided `tech_type` and `dual_use_flag` are resolved; the researcher need not assign a more precise event type unless the abstract clearly supports one. When an abstract does support a more specific type (deployment, contract_award, etc.), use that instead.

### Ruling 6 — collection scope (v1.4, revised)
**Encode both surveillance-relevant and infrastructure procurement.** Infrastructure deals (5G, fiber, backbone, data centers, broadband) are in scope because they form the H1 comparison timeline — Chinese vendor presence across all tech categories matters for the comparative analysis. Encode infrastructure records with `deal_type = infrastructure` and the appropriate `tech_type` (`telecom_dual_use`). Do not encode: purely promotional corporate news with no country-specific deal, generic ESG/sustainability announcements, job postings, or conference appearances with no transaction disclosed. When in doubt: if a specific country-vendor deal, trial, deployment, or agreement is named — encode it.

### Ruling 1 — the dual-use line
DRAFT RULE: code `clearly_repressive` only when the source itself ties the technology to monitoring of persons/speech/movement (facial recognition, social-media monitoring, "public safety" command centers with identification capability). Code `dual_use` for capability that *could* serve surveillance but is announced as civilian (general 5G, data centers, "smart city" with no identification component). Code `civilian` when there is no plausible surveillance application.

### Ruling 2 — date provenance
DRAFT RULE: prefer a stated signing/contract date; if only the release date exists, use it and set `date_basis = release_date_fallback`. Never silently use the release date as the event date.

### Ruling 3 — what is NOT an event
DRAFT RULE: a leadership-visit readout praising "cooperation" with no specific transaction = `announcement_only`, captured but excluded from procurement counts. 

### Ruling 4 — when `needs_review` fires
A record coded `announcement_only` with medium or high confidence is **finished** — it is correctly classified and excluded from procurement counts by Ruling 3. Do not flag it. A record with a private buyer but a confirmed event type is **finished** — `private_buyer = TRUE` carries that information forward to the merge stage. Reserve `needs_review = TRUE` for genuine blockers only:
- `event_type = unclear`: the source does not describe a specific transaction and you cannot classify it from context alone.
- `confidence = low`: fewer than two of the four core fields (buyer, event_type, tech_type, dual_use_flag) could be resolved — the record may not be usable.
- A multi-event split where shared context was assigned to only one child record and the other may be miscoded.
- An explicit ruling judgment required from the researcher: e.g., a source that could be coded either `mou` or `contract_award`; a buyer that is unlisted in the controlled vocab and needs a canonical name added before the record can merge onto the panel.

`buyer = unclear` alone does NOT trigger `needs_review` if the transaction itself is resolved — it is an informational gap, not a coding error.

---

## Ingestion paths

Every record enters the database through one of two mutually exclusive paths, permanently identified by `coding_method`. Do not conflate them at the merge or analysis stage.

### Path 1 — Loaded (`author_coded`)

Structured datasets (AIGS/Feldstein, AidData GCDFv3, V-Dem, Freedom House FOTN, CSIS Reconnecting Asia) are ingested by deterministic column-to-field mapping. The authors of those datasets applied their own coding methodology; this pipeline only re-labels their columns into the common schema. Fields absent from the source dataset are left empty rather than inferred; if a critical field such as `event_type` cannot be derived from the source columns, set `needs_review = TRUE`.

**Rule: author-coded datasets MUST NOT be passed through the LLM extraction step.** Running them through extraction would re-interpret already-coded data, add a second layer of inference error on top of the original coding decisions, and contaminate an authoritative structured source with pipeline-specific noise. If a loaded row is ambiguous, flag it for researcher review — do not re-extract it. The source of truth for those records is the dataset authors' methodology, not this pipeline's classification rules.

All `author_coded` records carry `source_origin = neutral_research` and a populated `source_dataset` and `license`. `source_url` should point to the dataset landing page or DOI, not an individual document.

### Path 2 — Extracted (`llm_extracted`)

Unstructured documents (vendor press releases, government tender notices, NGO reports, news articles) pass through three sequential steps:
1. **Retrieval / scraping** — collect.py queries source APIs and fetches page text.
2. **LLM extraction** — fields are populated against this codebook's field definitions and controlled vocabularies.
3. **Human validation gate** — a researcher reviews all `needs_review = TRUE` records and spot-checks a random sample of `needs_review = FALSE` records before any record is promoted to analysis-ready status.

`source_dataset` and `license` are empty for `llm_extracted` records; `source_url` is the exact document URL.

### Cross-validation

Where an `llm_extracted` event and an `author_coded` row describe the same country, tech-type, and approximate date, agreement between the two codings is external validation of the extraction pipeline's accuracy. Disagreement — the same event coded differently across the two paths — is an analytic signal, not an error to resolve silently. Record the discrepancy in `evidence_snippet` or a separate reconciliation log, and investigate whether it reflects a pipeline bias or a genuine ambiguity in the underlying source.

---

## Worked examples 

**Example A — clean surveillance event**
> Source (vendor): "Hikvision announced the deployment of its facial-recognition-enabled safe city platform across [City], in partnership with [Ministry], signed March 2024."

| field | value |
|---|---|
| buyer | Ministry of Interior |
| vendor | Hikvision |
| vendor_chinese | TRUE |
| source_type | vendor |
| event_type | deployment |
| deal_type | surveillance |
| tech_type | safe_city |
| dual_use_flag | clearly_repressive |
| event_date | 2024-03-01 |
| date_basis | signing_stated |
| confidence | high |
| coding_method | llm_extracted |
| source_dataset | |
| license | |
| source_origin | chinese_vendor |

**Example B **
> Source (Chinese state): "During the state visit, the two sides welcomed deepening digital cooperation and Huawei's role in the smart-city program."

DRAFT coding: `event_type = announcement_only`, `deal_type = unclear`, `tech_type = unclear`, `dual_use_flag = unclear`, `private_buyer = FALSE`, `needs_review = FALSE`, `coding_method = llm_extracted`, `source_type = chinese_state`, `source_dataset = ` (empty), `license = ` (empty), `source_origin = chinese_vendor`.
→ Why `needs_review = FALSE`: the record is correctly classified as `announcement_only` per Ruling 3. No researcher action is needed — it will be excluded from procurement counts at the merge stage. `needs_review` would only fire here if `event_type` remained `unclear` or `confidence = low`.
→ Why `source_origin = chinese_vendor`: the source is Chinese state media promoting PRC technology cooperation. Per the `source_origin` definition, Chinese state media maps to `chinese_vendor` (PRC-perspective promotion of Chinese technology), not `neutral_research`.

**Example C — loaded record from author-coded dataset**
> Source: AIGS/Feldstein dataset row — Egypt, Huawei, safe_city, 2019.

| field | value |
|---|---|
| buyer | MCIT |
| vendor | Huawei |
| vendor_chinese | TRUE |
| source_type | research_dataset |
| event_type | (mapped from AIGS column — e.g. deployment) |
| deal_type | surveillance |
| tech_type | safe_city |
| dual_use_flag | (mapped from AIGS tags if present; else empty) |
| event_date | 2019-01-01 |
| date_basis | estimated |
| confidence | high |
| coding_method | author_coded |
| source_dataset | AIGS_Feldstein |
| license | Carnegie public report — cite on use |
| source_origin | neutral_research |

→ No LLM extraction was applied. Fields not present in the AIGS schema are left empty rather than inferred. `source_type = research_dataset` distinguishes this row from all `llm_extracted` rows in any filter that uses `source_type` alone.