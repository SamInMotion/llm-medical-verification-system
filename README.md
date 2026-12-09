
# MedTermCheck

Audits LLM-generated medical entities against clinical ontologies (SNOMED-CT and ICD-10). It checks whether extracted codes exist, whether the description the model gives for a code agrees with the official description, whether the model's SNOMED concept ID matches the concept found for its term, and whether the entity appears in the input text.

The checks are combined into a score built from four signals and a status label.

## The Problem

LLMs can produce medical codes that look plausible but are wrong. A model might output "ICD-10: G31.9" for a patient with diabetes, which is a code for degenerative nervous system disease.

That code exists, so a simple existence check passes it. MedTermCheck also compares the model's own description of the code with the official description and flags the disagreement.

## Architecture

```text
Clinical Text Input
        |
        v
Claude API Extraction
(structured entity and code extraction)
        |
        v
Entity Routing
        |
        |-- Conditions, and any entity with a proposed code:
        |   verified below
        |
        |-- Procedures, medications, anatomy and other entities
        |   with no code, and mentions that are bare codes:
        |   status "Not verifiable", no score
        |
        v
Ontology Verification Layer
        |
        |-- ICD-10 Lookup
        |   (local CMS flat file, 74,719 codes)
        |   - Exact code match, plus a check of the model's description
        |     against the official description
        |   - Parent code and category code matches
        |
        |-- SNOMED-CT Lookup
        |   (Snowstorm API, embedded fallback dictionary of 20 concepts)
        |   - Concept search by term, preferred term retrieval
        |   - Comparison of the model's concept ID with the matched concept
        |
        |-- Source Text Grounding
        |   (rapidfuzz, threshold of 70)
        |   - Fuzzy match of the entity against the input text
        |   - Catches entities the model invented
        |
        v
Confidence Scoring
(4 signals plus a bonus)
        |
        v
Verification Report
````

## **Confidence Scoring**

Each verified entity receives a score between 0.0 and 1.0 based on four signals plus a convergence bonus:

| Signal                       | Weight | Why                                                                                                                                                                                                |
| ---------------------------- | ------ | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| ICD-10 code match            | 0.30   | Primary structured ontology. An exact match gets full credit. Parent and category matches get 0.6. An exact match whose official description disagrees with the model's own description gets none. |
| SNOMED-CT concept found      | 0.30   | Second ontology. Full credit when a concept is found. A concept ID from the model that differs from the matched concept caps the credit at 0.6.                                                    |
| Source text grounding        | 0.20   | Checks that the entity appears in the input text. Catches entities the LLM invented.                                                                                                               |
| LLM self-reported confidence | 0.10   | Weakest signal. The LLM is the system being audited, so its own confidence is the least trustworthy input and it is not independent evidence.                                                      |
| Convergent bonus             | 0.10   | Awarded when ICD-10, SNOMED-CT and the source text all confirm the entity.                                                                                                                         |

The model's confidence label is mapped to a number:

- High: 1.0
- Medium: 0.6
- Low: 0.3

### **Status Labels**

- **Grounded**: ICD-10 and SNOMED-CT both confirm the entity and it appears in the source text.
- **Partial**: One ontology confirms, or an ICD-10 match is only a parent or category match, or a SNOMED-CT concept ID disagrees with the matched concept.
- **Ungrounded**: Neither ontology confirms, including exact ICD-10 codes whose official description disagrees with the model's description.
- **Not verifiable**: No configured ontology covers the entity. This applies to procedures, medications, anatomy and other entities with no proposed code, and to mentions that are themselves code strings. These entities get no score and are left out of the average.

## **Setup**

### **Run Locally**

```
git clone https://github.com/SamInMotion/llm-medical-verification-system.git
cd llm-medical-verification-system
pip install -r requirements.txt
```

**Download ICD-10 data (optional but recommended):**

1. Go to the [CMS ICD-10 Codes](https://www.cms.gov/medicare/coding-billing/icd-10-codes?utm_source=chatgpt.com) page.
2. Download "Code Descriptions in Tabular Order".
3. Place the text file in `data/icd10cm_codes_2026.txt`.

If the file is missing, the system uses a built-in fallback covering 20 common conditions.

**Set your API key**, and optionally the extraction model (the default is `claude-sonnet-5-5`):

```
export ANTHROPIC_API_KEY=your-key-here
export MEDTERMCHECK_MODEL=claude-sonnet-5-5
```

**Run:**

```
python app.py
```

### **Run the Tests**

The test suite runs offline and needs no API key:

```
pip install -r requirements-dev.txt
python -m pytest
```

### **Run the Benchmark**

```
python -m evaluation.benchmark --api-key YOUR_KEY
```

## **Project Structure**

```
llm-medical-verification-system/
│
├── app.py                          # Gradio interface (HuggingFace Spaces entry point)
├── requirements.txt                # Python dependencies
├── requirements-dev.txt            # Test dependencies
├── pytest.ini                      # Test configuration
│
├── pipeline/
│   ├── extractor.py                # Claude API medical entity extraction
│   ├── verifier.py                 # Pipeline orchestration and entity routing
│   └── confidence.py               # 4-signal evidence scoring
│
├── ontology/
│   ├── icd_lookup.py               # CMS ICD-10-CM parser with fallback
│   └── snomed_client.py            # Snowstorm API client with fallback
│
├── evaluation/
│   ├── test_cases.json             # 22 annotated test cases
│   └── benchmark.py                # Accuracy measurement
│
├── tests/                          # Offline unit and characterisation tests
│
└── data/
    └── icd10cm_codes_2026.txt      # CMS flat file (download separately)
```

## **Limitations**

This is a research demo, not a clinical decision tool. It is not a general hallucination detector or a clinical validator. It checks that codes exist, that the model's description of a code agrees with the official one, that the model's concept ID matches the matched concept, and that the entity appears in the text.

- **Description check:** This is a self-consistency check. A model that gives a wrong code together with that code's true description passes. In a synthetic stress test on the ICD file, it flagged at least 95 percent of swaps to a code in a different category and about 62 percent of swaps within the same category. It wrongly flagged about 21 percent of correct codes when the model's description kept only 60 percent of the official words.
- **SNOMED-CT availability:** The public Snowstorm hosts were not reachable from the audit environment, so results use an embedded dictionary of 20 concepts and each result is labelled with its source. Grounded needs a SNOMED-CT match, so with the dictionary alone most correct conditions end at Partial.
- **Concept ID check:** The concept ID check compares the model's ID with the concept matched for its term. It flags a correct ID that names a more specific or more general concept than the matched one, and with the live API the matched concept is the first active search hit. In the recorded run it flagged no entity, but an ID that the dictionary cannot resolve cannot be told apart from an invalid one.
- **Not verifiable status:** Not verifiable means no configured ontology covers the entity. It does not mean the entity is wrong.
- **Evaluation set:** The evaluation set is small (22 annotated cases: 7 standard, 6 Norwegian, 3 non-medical or invented, 2 wrong-code, 2 rare and 2 ambiguous). Norwegian text support is functional but less tested than English.
- **API dependency:** Results depend on Claude API availability. The confidence score reflects verification evidence, not diagnostic correctness.

## **License**

The code is released under the MIT License (see `LICENSE`).

Third-party material is not covered by that license. ICD-10-CM data is published by CMS and NCHS and keeps its own terms. SNOMED CT is a registered trademark of SNOMED International, and use of SNOMED CT is subject to SNOMED International's license terms. The embedded dictionary holds 20 concept identifiers and terms for demonstration only.

## **Background**

Built by Samuel Okoe-Mensah.

The ontology verification approach extends work from my Master's thesis (Linguistics, Computational Track) at the University of Bergen on ontology-enriched machine learning for medical text classification. That work used the Neurological Examination Ontology (NEO, a 1,611-concept ontology derived from the SNOMED-CT hierarchy) and found that structured knowledge changed which features the classifier relied on, even when it did not improve overall accuracy.

### **Links**

- [Live Demo](https://huggingface.co/spaces/TWhip/medtermcheck?utm_source=chatgpt.com)
- [LinkedIn](https://www.linkedin.com/in/sammens/?utm_source=chatgpt.com)
- [GitHub](https://github.com/SamInMotion?utm_source=chatgpt.com)



