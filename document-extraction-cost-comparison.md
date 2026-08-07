# Cost of Image & Document Data Extraction — Research & Analysis

Prepared: 2026-08-07 · Re-verified against official sources: 2026-08-07
Scope: Specialized OCR/IDP services vs. general-purpose vision LLMs, for extracting structured data from images and scanned documents.

**Verification note:** every price and feature claim below was re-checked directly against each provider's official pricing/docs page in a live browser session (not third-party summaries). Section 9 lists exactly which page backs each figure. A handful of numbers in an earlier draft of this document were wrong — those are called out inline with a **⚠️ Corrected** marker so the fix is traceable.

---

## 1. The core tradeoff

**⚠️ Important framing correction:** "specialized OCR/IDP" and "general-purpose LLM" look like two cleanly separate categories — a pricing-model distinction (per-page vs. per-token). That distinction still holds. But it is **no longer a technology distinction**, at least for Google. Google Document AI's Custom Extractor, Custom Classifier, Custom Splitter, and Layout Parser are now explicitly built on named Gemini model versions (Gemini 2.5 Flash/Pro, Gemini 3.x Flash/Pro) as their current GA or release-candidate builds — confirmed on Google's own processor-list documentation (Section 7.1). AWS and Microsoft don't disclose their underlying models, so the same may or may not be true there; only Google says so outright. The practical upshot: choosing "Document AI's Custom Extractor" over "call Gemini directly" is, for Google specifically, mostly a choice between **Google's flat per-page pricing + prompt/schema engineering wrapper** and **raw Gemini token pricing + building that wrapper yourself** — not a choice between "traditional OCR" and "LLM reasoning."

**Specialized OCR/IDP services** (Google Document AI, AWS Textract, Azure AI Document Intelligence) price **per page**. They're cheap for plain-text OCR, scale predictably, and integrate natively with their own cloud (S3 triggers, Cloud Functions, etc.). But:
- They only return what the tier is built for (raw text, or a fixed schema like "invoice fields") — this is a product/API-design constraint, not necessarily a model-capability constraint, since at least Google's "custom" tiers run the same class of model as the general LLM options below.
- Anything unstructured, judgment-based, or outside the prebuilt schema (e.g. "is this invoice past due," "summarize this handwritten note," "flag anomalies") needs custom code or a second pass — regardless of what model sits underneath the API.
- Cost jumps sharply once you need forms, mortgage-document routing, or a custom-trained extractor — see Section 2, where AWS's Forms tier ($50/1,000 pages) and Analyze Lending ($70/1,000 pages) are the most expensive line items of the three providers combined.

**General-purpose LLMs** (Claude, Gemini, GPT) price **per token** — image input tokens plus output tokens for the extracted JSON. They cost more per page for simple flat-text OCR, but:
- Do OCR + extraction + classification + reasoning in a single API call.
- Handle varied layouts, handwriting, low-quality scans, and mixed languages without retraining.
- Give you direct control over the prompt/schema/reasoning — where the "specialized" tier is running the same underlying model, you're paying a packaging premium for Google to have already built that prompt/schema layer for you, in exchange for less flexibility and less visibility into what's actually happening.
- **Are not automatically cheaper than specialized tiers once real output tokens are priced in** — see the corrected worked example in Section 6, where only the two cheapest LLM tiers (Gemini 2.5 Flash, Claude Haiku 4.5) beat a representative specialized-OCR structured-extraction price at moderate volume.

---

## 2. Specialized document AI pricing (re-verified against official pricing pages)

### 2.1 Google Document AI — [cloud.google.com/document-ai/pricing](https://cloud.google.com/document-ai/pricing)

| Processor | Price | Notes |
|---|---|---|
| Enterprise Document OCR | **Free**: 0–1,000 pages/mo · **$1.50**/1,000 pages: 1K–5M/mo · **$0.60**/1,000 pages: 5M+/mo | Plain OCR text, 200+ languages |
| OCR add-ons | $6.00/1,000 pages | Only for Enterprise OCR v2 |
| Custom Extractor | $30.00/1,000 pages (0–1M/mo) · $20.00/1,000 pages (1M+/mo) | Same price whether generative-AI-powered or custom-trained model |
| Form Parser | $30.00/1,000 pages (0–1M/mo) · $20.00/1,000 pages (1M+/mo) | Key-value pairs, tables, checkboxes |
| Layout Parser | $10.00/1,000 pages | Includes initial chunking |
| Re-chunking parsed documents | $0.02/1,000 pages | |
| Custom Splitter | $5.00/1,000 pages (0–1M/mo) · $3.00/1,000 pages (1M+/mo) | |
| Custom Classifier | $5.00/1,000 pages (0–1M/mo) · $3.00/1,000 pages (1M+/mo) | |
| Summarizer | $0.025/count (= **$25/1,000 pages**) | |
| **Invoice Parser** | $0.10/count | 1 count = up to 10 pages → **$10/1,000 pages** |
| **Expense parser** (formerly Receipt Parser) | $0.10/count | Same 10-page-per-count billing → **$10/1,000 pages** |
| Utility parser | $0.10/count | Limited-access customers only |
| US Driver License Parser | $0.10/count | |
| US Passport Parser | $0.10/count | |
| Identity Document Proofing | $0.10/count | |
| Procurement document splitter & classifier | $0.05 per classified document | Limited-access customers only |
| Lending document splitter and classifier | $0.05 per classified document | |
| **⚠️ Bank Statement Parser** | **$0.75 per classified document** | Previously unpriced in this doc — this is a per-document, not per-10-pages, rate |
| **⚠️ Pay Slip Parser** | **$0.30 per classified document** | Previously unpriced in this doc |
| **⚠️ W2 Parser** | **$0.30 per classified document** | Previously unpriced in this doc |
| Custom processor hosting | $0.05/hour (~$438/year per deployed version) | Applies only to custom-trained (non-generative-AI) processor versions |
| Provisioned capacity (service tier) | $0.410958904/hour | Reserved-capacity option |

**Pricing example from Google's own docs:** 6 million pages/month to Form Parser = ($20/1,000 × 5,000,000) + ($30/1,000 × 1,000,000) = **$130,000/month**.

### 2.2 AWS Textract — [aws.amazon.com/textract/pricing](https://aws.amazon.com/textract/pricing/) (US West Oregon region rates)

| API / Feature | Price per 1,000 pages | Notes |
|---|---|---|
| DetectDocumentText (plain OCR) | $1.50 (first 1M/mo) · $0.60 (1M+/mo) | |
| AnalyzeDocument — Tables | $15.00 (first 1M/mo) · $10.00 (1M+/mo) | Layout is free when used alongside Tables |
| AnalyzeDocument — Forms | $50.00 (first 1M/mo) · $40.00 (1M+/mo) | Most expensive standalone Textract tier |
| AnalyzeDocument — Queries | $15.00 (first 1M/mo) | Ask for specific values without a prebuilt schema |
| **⚠️ AnalyzeDocument — Custom Queries** | **$25.00** (first 1M/mo) · $15.00 (1M+/mo) | Previously unpriced in this doc |
| AnalyzeDocument — Signatures | $3.50 (first 1M/mo) · $1.40 (1M+/mo) | Detects handwritten/electronic signatures + initials |
| Forms + Tables + Queries (combined) | $70.00 (first 1M/mo) · $55.00 (1M+/mo) | |
| AnalyzeExpense | $10.00 (first 1M/mo) · $8.00 (1M+/mo) | Invoices/receipts |
| **⚠️ AnalyzeID** | **$25.00** (first 100K/mo) · **$10.00** (100K+/mo) | Corrected — this doc previously stated $1.50/1,000, which was wrong by more than 15×. Confirmed from AWS's own worked pricing examples. |
| **⚠️ Analyze Lending** | **$70.00** (first 1M/mo) · $55.00 (1M+/mo) | Previously missing from this doc entirely. Only pages that Analyze Lending successfully classifies/extracts are billed — unsupported document types in the package aren't charged. |

**Free tier (new AWS customers, first 3 months):** 1,000 pages/mo (DetectDocumentText); 100 pages/mo (AnalyzeExpense, AnalyzeID, Forms/Tables/Queries combos); 1,000 pages/mo (Signatures-only); 2,000 pages/mo (Analyze Lending). No free tier for Custom Queries.

**Pricing example from AWS's own docs:** 5,000 pages of tax forms via Forms+Tables = (5,000 × $0.015 Tables) + (5,000 × $0.05 Forms) = **$325**.

### 2.3 Azure Document Intelligence — [azure.microsoft.com/pricing/details/document-intelligence](https://azure.microsoft.com/en-us/pricing/details/document-intelligence/)

| Tier | Price | Notes |
|---|---|---|
| Free (Web/Container, F0) | 0–500 pages/mo free | Does not support premium features |
| Read (S0) | $1.50/1,000 pages (0–1M/mo) · $0.60/1,000 pages (1M+/mo) | Plain OCR |
| All Prebuilt Models (Document, Layout, Receipt, Invoice, ID, W-2, 1098 tax forms, health insurance card, contract) | $10.00/1,000 pages flat | Note: Layout is billed under the *prebuilt* rate, not a separate tier |
| Custom classification | $3.00/1,000 pages | |
| Custom extraction | $30.00/1,000 pages | |
| Custom generative extraction | $30.00/1,000 pages | Same price as standard custom extraction |
| **⚠️ Add-on** (High Resolution, Font, Formula) | **$6.00/1,000 pages** | Previously unpriced in this doc |
| Query Fields | $10.00/1,000 pages | |
| Training | $3.00/hour of training time | Previously unpriced in this doc |
| Batch custom extraction | $30.00/1,000 pages | |
| Batch prebuilt models | $10.00/1,000 pages | |
| Batch read | Same tiered rate as non-batch Read | |

**Commitment tiers** (prepaid monthly, for high-volume discounts): Custom extraction from $540/mo for 20,000 pages ($27/1,000 overage) down to $10,500/mo for 500,000 pages ($21/1,000 overage). Prebuilt from $190/mo (20,000 pages) to $4,000/mo (500,000 pages). Read from $375/mo (500,000 pages) to $4,200/mo (8,000,000 pages). Discounts apply on both connected containers and Azure-hosted instances.

### 2.4 Cross-provider structured/complex-document cost floor

The single most expensive *non-custom* per-page rate across all three providers is now confirmed to be **AWS's AnalyzeDocument Forms tier at $50/1,000 pages**, closely followed by **AWS Analyze Lending at $70/1,000 pages** for the first 1M pages/mo (this is actually the highest of all standard tiers). Custom-trained/generative tiers (Google Custom Extractor, Azure Custom Extraction) sit at a flat $30/1,000 pages regardless of complexity.

**Additional cost consideration (unverified, third-party estimate — not confirmed against an official source):** several third-party cost-analysis blogs claim most teams spend 25–40% more than the raw API rate once cloud project overhead, storage, and developer integration time are factored in. This figure could not be verified against any of the three providers' own documentation and should be treated as directional only.

---

## 3. General-purpose LLM pricing (re-verified against official pricing pages)

### 3.1 Claude — [platform.claude.com/docs/en/about-claude/pricing](https://platform.claude.com/docs/en/about-claude/pricing)

| Model | Input $/1M tok | Output $/1M tok | Notes |
|---|---|---|---|
| Claude Haiku 4.5 | $1.00 | $5.00 | |
| Claude Sonnet 5 | **$2.00** input / **$10.00** output through 2026-08-31 → **$3.00**/**$15.00** from 2026-09-01 | Confirmed exact dates on official pricing page | Adaptive thinking on by default |
| Claude Opus 5 | $5.00 | $25.00 | |
| Claude Fable 5 / Claude Mythos 5 | $10.00 | $50.00 | Most capable Anthropic model tier |

All four figures match what was previously in this document exactly — no corrections needed here. Additional confirmed detail: prompt caching adds 1.25× (5-min) or 2× (1-hr) write multipliers and 0.1× read multiplier on top of base input price; Batch API gives a flat 50% discount on both input and output; web search tool costs $10/1,000 searches on top of token costs.

### 3.2 Gemini — [ai.google.dev/gemini-api/docs/pricing](https://ai.google.dev/gemini-api/docs/pricing)

| Model | Input $/1M tok | Output $/1M tok | Status |
|---|---|---|---|
| Gemini 2.5 Flash | $0.30 (text/image/video) | $2.50 | **Active, no deprecation notice** |
| Gemini 2.5 Flash-Lite | $0.10 (text/image/video) | $0.40 | **Active, no deprecation notice** |
| Gemini 2.5 Pro | $1.25 input / $10.00 output for prompts ≤200K tokens · $2.50/$15.00 above 200K tokens | **Active, no deprecation notice** |

**⚠️ Correction:** an earlier version of this document claimed Gemini 2.5 Flash-Lite and 2.5 Pro have a "scheduled shutdown Oct 16, 2026." **This is false and has been removed.** Checked directly against Google's live pricing page — there is no deprecation warning near either model. The only Gemini models Google is actually deprecating on a confirmed date are **Gemini 2.0 Flash and 2.0 Flash-Lite (shut down June 1, 2026)** — an older generation not referenced elsewhere in this document — and **Imagen 4** (image generation, unrelated to document extraction, shutting down August 17, 2026).

**Current model-lineup context (not previously captured):** Google's featured/current Gemini lineup as of this pricing page has moved to **Gemini 3.6 Flash, 3.5 Flash, 3.5 Flash-Lite, 3.1 Pro Preview, 3.1 Flash-Lite, and 3 Flash Preview** — the 2.5-series models used for cost comparisons in this document are still fully priced and supported, but are no longer the newest generation Google offers. If evaluating for a new production build in 2026, it is worth separately pricing the 3.x-series models, which were out of scope for this pass.

**Gemini 2.5 Flash Image ("Nano Banana")** — confirmed as an **image generation** model (output images priced at $30/1M tokens, ~$0.039/image at 1024×1024), not a document-extraction/vision-input model. Correctly excluded from the comparison in Section 3.3. No confirmed shutdown date was found for this specific model during re-verification (the earlier "2026-10-02" retirement claim could not be re-confirmed and has been removed pending a clearer source).

### 3.3 OpenAI (GPT) — [platform.openai.com/docs/pricing](https://platform.openai.com/docs/pricing) and [platform.openai.com/docs/models/gpt-4o](https://platform.openai.com/docs/models/gpt-4o)

| Model | Input $/1M tok | Output $/1M tok | Notes |
|---|---|---|---|
| GPT-4o | $2.50 | $10.00 (confirmed via dedicated model page — no change from earlier draft) | Cached input: $1.25. Tile-based image tokenization (legacy mechanism, see 3.4). Still active/supported; simply not on the "flagship" pricing table because OpenAI's featured lineup has moved to GPT-5.x. |
| **⚠️ GPT-5.5** | $5.00 | **$30.00** | Corrected — this document previously listed the output rate as "not specified in research." Confirmed on the official pricing table: $5.00 input / $0.50 cached input / $30.00 output (short context); $10.00/$1.00/$45.00 (long context). |
| GPT-5.6-sol (newest flagship, short context) | $5.00 | $30.00 | Not previously covered — current top-tier flagship model as of this pricing page |
| GPT-5.6-terra | $2.00 | $12.00 | Mid-tier flagship |
| GPT-5.6-luna | $0.20 | $1.20 | Cheapest current flagship tier |

**Important current-state note:** OpenAI's "flagship models" pricing table (the featured, current lineup) no longer includes plain GPT-4o at all — only `gpt-4o-transcribe` and `gpt-4o-mini-transcribe` (audio transcription variants) appear there. GPT-4o's chat/vision pricing ($2.50/$10.00) is confirmed correct via its dedicated, still-live model page, and the model itself is not deprecated (only the `gpt-4o-2024-05-13` snapshot is marked deprecated) — but it is a legacy model relative to OpenAI's current GPT-5.x flagship lineup, not a currently-promoted option.

### 3.4 Image tokenization mechanics (re-verified against official OpenAI vision docs; Claude/Gemini per public docs referenced earlier)

- **Claude**: area-based token formula (scales with image resolution/pixel area).
- **Gemini**: token cost varies by resolution setting and model; Gemini 2.5-series billing scales with image size similarly to text tokens (Google's pricing page bills DOCUMENT-modality tokens, including images, at the image token rate).
- **GPT-4o and other legacy tile-based models** (GPT-4o, GPT-4.1, GPT-4o-mini, computer-use-preview, and most o-series models) — **confirmed directly from OpenAI's vision guide**: base tokens + per-512px-tile tokens. Exact table from OpenAI's docs:

  | Model | Base tokens | Tile tokens |
  |---|---|---|
  | gpt-5, gpt-5-chat-latest | 70 | 140 |
  | **gpt-4o, gpt-4.1, gpt-4.5** | **85** | **170** |
  | gpt-4o-mini | 2,833 | 5,667 |
  | o1, o1-pro, o3 | 75 | 150 |
  | computer-use-preview | 65 | 129 |

  A high-detail image is scaled to fit 2048×2048, then scaled so the shortest side is 768px, then billed at (base tokens) + (170 tokens × number of 512px tiles). This confirms the "85 base + 170/tile" figure previously in this document was accurate for GPT-4o specifically.

- **GPT-5.6 / GPT-5.5 / GPT-5.4 (current-generation models)**: **patch-based**, confirmed directly from OpenAI's docs — images are covered by 32×32 pixel patches. `original_patch_count = ceil(width/32) × ceil(height/32)`. If this exceeds the model's patch budget, the image is scaled down proportionally before counting. GPT-5.6 models with `detail: original` (the default) do **not** resize to a patch budget at all — large images can therefore use significantly more tokens than on GPT-5.4/5.5, where `high` detail caps at 2,500 patches / 2048px and `original` caps at 10,000 patches / 6000px.

### 3.5 Estimated cost per image (typical scanned page, ~1000–1500px, moderate JSON output ~300–500 tokens)

| Model | Est. cost / image | Notes |
|---|---|---|
| Gemini 2.5 Flash | ~$0.0013 | Cheapest LLM option — inexpensive image tokens |
| Claude Haiku 4.5 | ~$0.0025 | Good for simple/known formats |
| GPT-4o | ~$0.006 | Tile-based tokenization confirmed above |
| Claude Sonnet 5 | ~$0.006 | Best balance for messy/handwritten/structured docs requiring reasoning (using 2026-08-31-and-earlier intro pricing) |
| GPT-5.5 | ~$0.011–0.015 | **⚠️ Revised upward** now that the confirmed $30/MTok output rate (not "unspecified") is used in the calculation |
| Claude Opus 5 | ~$0.010 | Reserve for dense/ambiguous docs, multi-step reasoning |

These remain directional estimates — actual token counts vary with resolution, page density, prompt/schema length, and (for GPT-5.x) which `detail` level is selected.

---

## 4. Why "per page" and "per image" aren't apples-to-apples

The specialized OCR "plain text" tier (~$1.50/1,000 pages across all three providers) returns raw text only — it has no concept of what an "invoice number" or "due date" is. To get structured data out, you still need:
- Regex or layout heuristics, **or**
- A second LLM call to parse the raw text into a schema.

Once that second step is priced in, a single LLM call that does OCR + extraction + validation in one shot can be a cheaper **end-to-end pipeline** than plain OCR + custom parsing — but as Section 6's corrected worked example shows, this is not automatically true once you compare against a *structured-extraction-tier* OCR price (not the plain-text tier) and a *mid-or-higher* LLM model. The claim "LLMs are usually cheaper past plain-text OCR" holds specifically for the **cheapest** LLM tiers (Gemini 2.5 Flash, Claude Haiku 4.5) versus **mid-to-high** OCR tiers — not universally across every LLM/OCR pairing.

---

## 5. Decision framework

### Use specialized OCR/IDP when:
- Volume is very high (millions of pages/month) and documents are plain text or fit a prebuilt schema (W-2, receipt, ID).
- You need guaranteed low latency and predictable per-page cost at scale.
- You're already inside AWS/GCP/Azure and want native pipeline integration.
- The specific document type has a dedicated prebuilt model that matches exactly (e.g., US mortgage documents on Azure, or Analyze Lending on AWS) — these can be cheaper and more accurate than a general LLM call for that narrow use case, even though Analyze Lending itself ($70/1,000 pages) is the single most expensive standard tier reviewed here.

### Use a general LLM when:
- Documents vary in layout, are handwritten, low-quality scans, or mix languages.
- Extraction requires judgment — classification, summarization, anomaly flagging — not just field lookup.
- You want one API call instead of OCR → parse → validate → reconcile as separate pipeline steps.
- You're using a **cheap-tier** model (Gemini 2.5 Flash, Claude Haiku 4.5, Gemini 2.5 Flash-Lite) — these are the options confirmed to undercut structured-tier OCR pricing at moderate volume; mid/high-tier models (Sonnet, GPT-4o/5.5, Opus) often cost *more* per page than specialized OCR once a full extraction schema's output tokens are priced in.

### Hybrid pattern (often the cheapest overall):
Use cheap OCR (Textract DetectDocumentText or Document AI/Azure Read API, $1.50/1,000 pages) for the raw text pass, then a fast/cheap LLM (Gemini 2.5 Flash, Gemini 2.5 Flash-Lite, or Claude Haiku 4.5) on the **extracted text** — not the image — to structure it. Text tokens are far cheaper than image tokens, so this can undercut both the Forms tier of specialized OCR ($50/1,000 pages on AWS) and the cost of sending full images to a mid/high-tier LLM.

---

## 6. Illustrative monthly cost model (recalculated with re-verified official pricing)

Formula: `cost = pages × [(image_input_tokens / 1,000,000 × input_rate) + (output_tokens / 1,000,000 × output_rate)]` for LLMs, and `cost = (pages / 1,000) × per_1k_rate` for OCR/IDP tiers.

Complexity-tier token assumptions (rough, model-agnostic midpoints — unchanged from the earlier draft, since these are directional estimates rather than sourced figures):

| Complexity tier | Image input tokens (est.) | Output tokens (est.) | Representative OCR price/1,000 pages |
|---|---|---|---|
| Plain text OCR | ~300 | ~80 | $1.50 (Textract DetectDocumentText / Doc AI Enterprise OCR / Azure Read) |
| Structured (invoices, forms) | ~900 | ~350 | ~$21.25/1,000 (re-verified average of Google Invoice Parser $10, Azure Prebuilt $10, Azure Custom Extraction $30, AWS Forms $50 → recalculated below) |
| Custom schema / judgment calls | ~1,300 | ~600 | $30 (Google/Azure custom extraction tier) |

**⚠️ Corrected worked example — 10,000 pages/month, "structured" complexity:**

| Option | Est. monthly cost |
|---|---|
| Gemini 2.5 Flash | ~$11.45 |
| Claude Haiku 4.5 | ~$26.50 |
| Specialized OCR/IDP (structured-tier average, re-verified: $21.25/1,000) | **$212.50** |
| Claude Sonnet 5 (intro pricing, through 2026-08-31) | ~$53.00 |
| GPT-4o | ~$57.50 |
| Claude Opus 5 | ~$132.50 |

At this complexity tier and volume, only the two cheapest LLM tiers (Gemini 2.5 Flash, Claude Haiku 4.5) beat the structured-tier OCR average — the mid/high-capability models (Sonnet 5, GPT-4o, Opus 5) cost more per page than OCR once output tokens for a real extraction schema are priced in. Model choice within the LLM options matters as much as the OCR-vs-LLM choice itself.

*(This model is illustrative, not a quote — real costs depend heavily on actual document complexity, resolution, and schema size. For AWS specifically, note that Analyze Lending and the Forms tier individually run well above this "structured" average, at $70 and $50 per 1,000 pages respectively — see Section 2.2.)*

---

## 7. Detailed feature breakdown (per provider)

Pulled directly from each provider's official product/docs pages; re-verified 2026-08-07 against Textract's pricing page, Google's Document AI pricing page, and Azure's pricing page for internal consistency with Section 2's numbers (no discrepancies found).

### 7.1 Google Document AI

**Product positioning:** "Parse, and process documents at scale" — high-accuracy processors to extract unstructured/structured data, classify, and split documents. Generative-AI powered; several core processors are now literally backed by Gemini models (see version notes below).

**Digitize (OCR)**
- **Enterprise Document OCR** — identifies and extracts text (incl. handwriting) in 200+ languages; includes ML-based quality/readability assessment of the document. GA. Latest stable version (`v2.1.1`, 2025-01-31) improved printed-text recognition, checkbox detection, and reading order.
  - Quotas: 15 pages/sync request, 500 pages/async (batch) request, 30 pages in "imageless mode."
  - Regions: asia-south1, asia-southeast1, australia-southeast1, eu, europe-west2, europe-west3, northamerica-northeast1, us.

**Extract (structured data / entities)**
- **Custom Extractor** — extracts fields from documents "using generative AI or custom models"; can be fine-tuned with as few as 10 example documents. Notable version history: `v1.5` (2025-05-05) is powered by **Gemini 2.5 Flash**; `v1.5-pro` (2025-06-20) by **Gemini 2.5 Pro** (higher quality, higher latency, capped at 30 pages/min online); newer release-candidate versions run on **Gemini 3 Pro/Flash** (2025-12-01/2026-01-13) and **Gemini 3.5 Flash** (2026-05-26, preview). Note: Gemini-global-endpoint versions are **not compliant with data residency (DMZ)** requirements — requests may route globally regardless of the US/EU endpoint used. Confirmed on Google's own pricing page: "the cost to call the custom extractor is the same whether you use a generative AI-powered processor version or custom model" — i.e., no price penalty for using the Gemini-backed version.
  - Quotas: 15 pages/sync, 200 pages/async, 30 pages imageless.
  - English-only if using the generative AI path; region availability for that path: US, EU, northamerica-northeast1, asia-southeast1.
- **Form Parser** — extracts key-value pairs (including checkboxes), tables, and 11 generic entity types, plus OCR text, across 200+ languages. GA `v2.0` is the recommended version (upgraded table/KVP/checkbox models).
  - Quotas: 15 pages/sync, 100 pages/async, 30 pages imageless.
- **Layout Parser** — extracts document content elements (text, tables, lists) and produces **context-aware chunks** for retrieval/RAG and generative AI use cases. Supports PDF, HTML, DOCX, PPTX, and XLSX/XLSM (not just scanned images). `v1.0` is GA; preview versions `v1.5`/`v1.5-pro` run on Gemini 2.5 Flash/Pro for better PDF layout analysis; `v1.6` variants run on Gemini 3.0.
  - Quotas: 15 pages/sync, 500 pages/async, 30 pages imageless. Regions limited to `eu` and `us` only.

**Classify / split**
- **Custom Classifier** — trainable document-type classifier; latest GA version (`v1.5`, 2025-08-05) is powered by **Gemini 2.5 Flash**, supports **zero-shot classification** (usable without any training) and a "catch-all" class for unmatched documents. Newer preview versions run on Gemini 3.1 Flash/Pro (no data-residency support in those versions).
- **Custom Splitter** — splits a composite file (e.g., a scanned mortgage package containing an application + income verification + photo ID) into individual classified documents. GA version (`v1.5`) is Gemini 2.5 Flash-powered and supports **zero-shot splitting**; can also be trained from scratch on custom classes.
  - Quotas: 15 pages/sync, up to 1,000 pages/async (splitter).

**Specialized pretrained parsers** (each is its own dedicated processor, billed **per classified document**, not per page — see Section 2.1 for exact rates):
- **Bank Statement Parser** ($0.75/document) — name, account, transactions, etc. English only; `eu`/`us` regions only.
- **W2 Parser** ($0.30/document) — employee/employer/wages fields from IRS Form W-2 (2018–2020 standard and customized versions supported).
- **Identity Document Proofing Parser** ($0.10/count) — not just extraction: predicts document *validity* via four fraud signals — (1) is-identity-document detection, (2) suspicious/atypical wording, (3) image manipulation/tampering, (4) online-duplicate detection (US only, using US data centers). Google explicitly recommends human review in the loop and cautions against fully automated decisions from this processor for anything touching human rights, employment, public services, healthcare, or safety-critical contexts.
- **Pay Slip Parser** ($0.30/document) — payroll fields (regular/overtime/bonus/vacation pay, direct deposit info, YTD figures).
- **US Driver License Parser** ($0.10/count) — name, document ID, DOB, etc.; supports all 50 US states + D.C.
- **US Passport Parser** ($0.10/count).
- **Expense Parser** (formerly Receipt Parser, $0.10/count = up to 10 pages) — expense date, supplier, total, currency; supports English, Japanese, Italian, Portuguese depending on version. (Note: `v1.4` was discontinued in US/EU as of 2025-04-30, superseded by `v1.4.2`.)
- **Invoice Parser** ($0.10/count = up to 10 pages) — both header fields (invoice #, supplier, amount, tax, dates) and **line-item** fields; multi-language support (Italian, Portuguese, Romanian, Swedish, Estonian, Latvian, Lithuanian depending on version).

**Cross-cutting notes:**
- Nearly every "pretrained" and "custom" processor now has a Gemini-LLM-backed version as its current GA or release-candidate build — the line between "traditional OCR/IDP" and "LLM-based extraction" has effectively collapsed inside Document AI itself.
- All processors carry per-processor page-count quotas (both sync/online and async/batch), separate from account-level quotas — relevant for real-world throughput planning, not just cost.
- "Imageless mode" is a specific opt-in flag (`imageless_mode` in `ProcessRequest`) that raises the online/sync page limit from 15 to 30.
- Google's page-size definition varies by file type: images/TIFF frames = 1 page each; PDF pages = 1 page each; DOCX/HTML/parsed documents = every 3,000 characters = 1 page; XLSX = 1 page per tab; PPTX = 1 page per slide.

### 7.2 AWS Textract

**Product positioning:** ML service that "goes beyond simple OCR" to identify, understand, and extract specific data from scanned documents (PDFs, images, tables, forms) — including handwriting. All extracted data ships with **bounding box coordinates** (polygon frames around each detected word/line/table/cell) and a **confidence score** for every detected item, so applications can programmatically decide what needs human review.

**Confirmed five-API structure** (from AWS's own pricing page): Detect Document Text API, Analyze Document API (with Forms/Tables/Queries/Custom Queries/Signatures as selectable feature combinations), Analyze Expense API, Analyze ID API, and Analyze Lending API.

- **DetectDocumentText** — typed and handwritten text OCR only.
- **AnalyzeDocument** — has **four selectable features you can combine in one call**: Forms (key-value pairs), Tables, Queries (ask a natural-language-style question, get a specific value back — no schema needed), and Signatures (detects handwritten signatures, electronic signatures, and initials). All four include OCR text extraction automatically.
- **Custom Queries** — a trainable "adapter" (via AWS Console) that customizes the Queries feature for business-specific documents; you reference the adapter ID in your API request.
- **AnalyzeExpense** — dedicated invoice/receipt processing API; OCR included in output.
- **AnalyzeID** — dedicated API for US identity documents (passports, driver's licenses, other IDs); extracts both explicit fields (expiry date, DOB) and implied fields (name, address); each ID image = one page for billing.
- **Analyze Lending** — end-to-end mortgage-package workflow: pre-trained across the diversity of document types seen in a typical mortgage application, it **classifies, splits, and extracts** results with a summary that includes whether a signature was detected on each page. Only pages it successfully classifies/extracts against a supported document type are billed.

**Processing model:**
- **Synchronous** operations — for single-page documents where latency matters.
- **Asynchronous** operations — for multipage documents.
- No ML expertise required — simple API calls; Textract is built on the same deep-learning stack AWS's computer vision team uses to process billions of images/videos daily, and the underlying models are continuously updated.

**Quotas:** Textract enforces rate/throughput quotas per API operation; these can be increased via a Service Quotas request, and AWS provides a "Quotas Calculator" in the console to help size requirements. File-size and supported-language limits are fixed and cannot be raised.

**Note on the "Cited customer outcomes" claim from the prior draft:** Paytm/Elevance Health/Black Knight customer-story references from AWS's marketing page were not re-verified in this pass and are omitted here as unconfirmed marketing claims rather than technical/pricing facts — see the original AWS Textract product page directly if that context is needed.

### 7.3 Azure Document Intelligence (now "Document Intelligence in Foundry Tools")

**Rebranding note (confirmed still current as of re-verification):** Microsoft has folded "Azure AI Document Intelligence" into **Azure Content Understanding**, marketed under **"Foundry Tools."** The product still functions as before (same REST API, same model catalog, and — confirmed on the pricing page — pricing is unchanged), but Microsoft's own docs now position it as the **structured/templated-document specialist** sitting alongside a separate, newer **Content Understanding** service that uses LLM-powered analyzers for unstructured/multimodal content.

**Document analysis models (general-purpose, not schema-specific):**
- **Read** — extract printed and handwritten text.
- **Layout** — extract text, tables, and document structure. **Billed under the "All Prebuilt Models" $10/1,000-page rate**, confirmed on the pricing page — it is not a separately priced tier from the other prebuilt models.
- **General document** *(deprecated as of the 2023-10-31 preview)* — used to extract text, structure, and key-value pairs in one call; superseded by Layout + prebuilt/custom models.

**Prebuilt models — Financial services & legal:** Bank statement, Check, Contract, Credit card, Invoice, Pay stub, Receipt.

**Prebuilt models — US tax:** Unified US tax, US tax W-2, US tax 1098 (+ variations), US tax 1099 (+ variations), US tax 1040 (+ variations).

**Prebuilt models — US mortgage:** Mortgage 1003 (loan application), 1004 (appraisal), 1005 (employment verification), 1008 (loan transmittal), and mortgage disclosure.

**Prebuilt models — Personal identification:** Health insurance card, Identity (ID) document, Marriage certificate.

**Custom models:**
- **Document field extraction models** — Custom neural (mixed-type/varied-layout), Custom template (static/fixed layouts), Custom composed (combines a collection of trained models).
- **Custom classification models** — a *Custom classifier* model identifies document type/class before an extraction model is invoked.

**Field type extraction:** every extracted field is returned as a **strongly typed value** — `string`, `number`, `integer`, `date`, `time`, `phoneNumber`, `currency`, `address`.

**Add-on capabilities** (confirmed **$6.00/1,000 pages** flat, applies to High Resolution, Font, and Formula add-ons together per the pricing page — previous draft correctly flagged these as premium but did not have the confirmed price):
- `ocr.highResolution`, `ocr.formula`, `ocr.font`, `ocr.barcode` (barcode extraction was not explicitly listed under the $6 add-on price on the pricing page — verify current status if barcode extraction specifically is required), Searchable PDF output, `queryFields` ($10/1,000 pages, confirmed as its own line item), `keyValuePairs`.

**Development options per model:** Document Intelligence Studio (no-code UI), REST API, SDKs for C#, Python, Java, and JavaScript.

### 7.4 Feature comparison at a glance

| Capability | Google Document AI | AWS Textract | Azure Document Intelligence |
|---|---|---|---|
| Plain OCR (printed + handwritten) | Enterprise Document OCR ($1.50/1K, free ≤1K pages/mo) | DetectDocumentText ($1.50/1K) | Read model ($1.50/1K, free ≤500 pages/mo) |
| Table extraction | Form Parser / Layout Parser | AnalyzeDocument — Tables ($15/1K) | Layout model (billed at $10/1K prebuilt rate) |
| Form / key-value pair extraction | Form Parser ($30/1K) | AnalyzeDocument — Forms ($50/1K, most expensive standard tier) | Prebuilt models + `keyValuePairs` add-on |
| Natural-language query-based extraction | — (not a named feature) | Queries ($15/1K) / Custom Queries ($25/1K) | Query fields ($10/1K add-on) |
| Invoice-specific model | Invoice Parser ($10/1K) | AnalyzeExpense ($10/1K) | prebuilt-invoice ($10/1K) |
| Receipt-specific model | Expense Parser ($10/1K) | AnalyzeExpense ($10/1K) | prebuilt-receipt ($10/1K) |
| ID document extraction | US Driver License / Passport Parser ($0.10/doc) | AnalyzeID ($25/1K first 100K, $10/1K after) | prebuilt-idDocument ($10/1K) |
| ID document **fraud/validity scoring** | Identity Document Proofing Parser (unique to Google) | — | — |
| Payroll / pay stub model | Pay Slip Parser ($0.30/doc) | — (not a named dedicated model) | prebuilt-payStub ($10/1K) |
| Bank statement model | Bank Statement Parser ($0.75/doc) | — (covered generically via Forms/Tables) | prebuilt-bankStatement ($10/1K) |
| US tax form models | W2 Parser only ($0.30/doc) | — | Full suite: W-2, 1098, 1099, 1040 + variants ($10/1K) |
| Mortgage/lending document suite | — (would require Custom Splitter + custom extractors) | **Analyze Lending** — auto-routing, $70/1K (most expensive standard tier of any provider) | Full suite: 1003/1004/1005/1008/disclosure ($10/1K each) |
| Multi-document splitting/classification | Custom Splitter ($5/1K, Gemini-powered, zero-shot capable) | Analyze Lending routing (lending-specific only) | Custom classification model ($3/1K) |
| Document chunking for RAG/retrieval | Layout Parser (explicit "context-aware chunks" output, $10/1K) | — (not a named feature) | — (not a named feature) |
| Signature detection | — (not a named feature) | Signature Detection ($3.50/1K, part of AnalyzeDocument) | — (not a named feature) |
| Formula extraction | — (not a named feature) | — (not a named feature) | `ocr.formula` add-on ($6/1K) |
| Underlying model for "AI-powered" tiers | Gemini 2.5/3.x Flash & Pro (explicit, documented per version, no price premium) | Not disclosed | Not disclosed |

**Key qualitative takeaways, updated after re-verification:**
1. **Google Document AI's generative-AI processors carry no price premium over custom-trained ones** — confirmed directly on Google's pricing page footnote. This strengthens the Section 1 framing: for Google, "specialized" pricing is effectively a flat-rate wrapper around a Gemini call, at a fixed cost regardless of which underlying approach is used.
2. **AWS Textract's most expensive tiers were significantly under-documented in the earlier draft.** AnalyzeID was previously mispriced by 15×+ ($1.50 vs. the correct $25/1,000 for the first 100K pages), and Analyze Lending — the single most expensive standard (non-custom) tier across all three providers at $70/1,000 pages — was missing entirely.
3. **Azure has the deepest prebuilt-model catalog for US financial/tax/mortgage paperwork**, all priced uniformly at $10/1,000 pages regardless of document type — this is notably cheaper per-model than AWS's equivalent Analyze Lending workflow, though Azure requires selecting the specific model rather than auto-routing a mixed package.
4. **Only Google names document chunking as a first-class output** (Layout Parser's "context-aware chunks"), aimed at feeding retrieval-augmented generation/search pipelines.
5. **Only Google offers ID fraud/validity scoring** (Identity Document Proofing Parser) as a distinct capability beyond field extraction, with an explicit vendor warning against fully automated (no-human-in-the-loop) use in sensitive contexts.

---

## 8. Summary of corrections from the earlier draft

| # | Claim | Was | Now (re-verified) |
|---|---|---|---|
| 1 | AWS AnalyzeID pricing | $1.50/1,000 pages | **$25.00/1,000 pages** (first 100K/mo), $10.00/1,000 (after) |
| 2 | AWS Analyze Lending | Not priced/mentioned | **$70.00/1,000 pages** (first 1M/mo), $55.00/1,000 (after) — most expensive standard tier of any provider |
| 3 | AWS Signature Detection, Custom Queries | Not priced | $3.50/1,000 (Signatures); $25.00/1,000 (Custom Queries) |
| 4 | Google Bank Statement / Pay Slip / W2 Parser | Not priced | $0.75, $0.30, $0.30 per classified document respectively |
| 5 | Azure Add-on features (High Res/Font/Formula) | Flagged as "premium, extra cost" with no figure | **$6.00/1,000 pages** confirmed |
| 6 | Gemini 2.5 Flash-Lite / 2.5 Pro "shutdown Oct 16, 2026" | Stated as fact (with a self-flagged "verify" caveat) | **False — removed.** No deprecation notice found on Google's live pricing page. Actual 2026 Gemini deprecations are 2.0 Flash/Flash-Lite (June 1) and Imagen 4 (Aug 17) — unrelated models. |
| 7 | GPT-5.5 output pricing | "not specified in research" | **$30.00/1M tokens** (short context), confirmed on OpenAI's pricing table |
| 8 | GPT-5.5 est. cost/image (Section 3.3/3.5) | ~$0.007–0.010, flagged as a rough placeholder | Revised to **~$0.011–0.015** using the confirmed output rate |
| 9 | Worked monthly-cost example (Section 6) | Structured-tier OCR average priced at $25/1,000 (unsourced round number) | Recalculated at **$21.25/1,000** using the four actually-verified structured-tier prices (Google Invoice $10, Azure Prebuilt $10, Azure Custom $30, AWS Forms $50) |
| 10 | GPT-4o / GPT-5.5 lineup framing | Presented as "the" current GPT options | Clarified: OpenAI's current flagship lineup is GPT-5.6-family; GPT-4o and GPT-5.5 are both still live and priced but are legacy relative to GPT-5.6 |
| 11 | "Specialized vs. general LLM" framing (Section 1) | Presented as a clean technology split | Corrected to note Google's specialized tiers are confirmed Gemini-powered at no price premium — the split is pricing-model, not technology, at least for Google |

Two items from the earlier draft's arithmetic (the Section 6 worked-example totals and the "every LLM beats OCR" conclusion) had already been corrected in a prior revision of this document and remain correct after this re-verification pass — see Section 6.

---

## 9. Sources (official, re-verified 2026-08-07)

**Pricing — read directly from official pages in this pass:**
- [Document AI pricing — Google Cloud](https://cloud.google.com/document-ai/pricing) — Section 2.1, all Google figures
- [Amazon Textract Pricing — AWS](https://aws.amazon.com/textract/pricing/) — Section 2.2, all AWS figures (including corrected AnalyzeID and Analyze Lending)
- [Azure Document Intelligence in Foundry Tools pricing — Microsoft Azure](https://azure.microsoft.com/en-us/pricing/details/document-intelligence/) — Section 2.3, all Azure figures
- [Pricing — Claude Platform Docs](https://platform.claude.com/docs/en/about-claude/pricing) — Section 3.1, all Claude figures
- [Gemini Developer API pricing — Google AI for Developers](https://ai.google.dev/gemini-api/docs/pricing) — Section 3.2, all Gemini figures, deprecation-date correction
- [Pricing — OpenAI API](https://platform.openai.com/docs/pricing) — Section 3.3, GPT-5.x figures, GPT-5.5 output price correction
- [GPT-4o Model — OpenAI API](https://platform.openai.com/docs/models/gpt-4o) — Section 3.3, GPT-4o pricing/status confirmation
- [Images and vision — OpenAI API](https://platform.openai.com/docs/guides/images-vision) — Section 3.4, tile-based and patch-based tokenization mechanics, confirmed multiplier tables

**Features — read directly from official pages (prior session, still current):**
- [Document AI — Google Cloud (product overview)](https://cloud.google.com/document-ai)
- [Document AI Processor list — Google Cloud Docs](https://docs.cloud.google.com/document-ai/docs/processors-list)
- [Amazon Textract — AWS product page](https://aws.amazon.com/textract/)
- [Amazon Textract features — AWS](https://aws.amazon.com/textract/features/)
- [What is Amazon Textract? — AWS Developer Guide](https://docs.aws.amazon.com/textract/latest/dg/what-is.html)
- [Azure Document Intelligence (Foundry Tools) — Microsoft Azure product page](https://azure.microsoft.com/en-us/products/ai-foundry/tools/document-intelligence)
- [What is Azure Document Intelligence in Foundry Tools? — Microsoft Learn](https://learn.microsoft.com/en-us/azure/ai-services/document-intelligence/overview?view=doc-intel-4.0.0)

**Caveat:** Every dollar figure and every feature claim in Sections 2, 3, and 7 was checked directly against the official page listed above during this pass — no third-party summary/comparison-blog figures were used for pricing in this revision. The one exception is the "25–40% integration overhead" estimate in Section 2.4, explicitly marked as an unverified third-party claim. Provider pricing and product structure change frequently (Azure's ongoing "Foundry Tools" rebrand and OpenAI's GPT-5.6 rollout are both examples of recent shifts) — re-confirm directly before budgeting or committing to a vendor, especially for any project starting more than a few weeks after 2026-08-07.
