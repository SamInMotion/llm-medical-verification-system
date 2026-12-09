"""
Confidence scoring for verified medical entities.

Uses four independent signals to produce a reproducible score.
Every score can be reconstructed from the evidence dictionary alone.
No black-box probability model. This matters for regulated-domain
audit tools where reproducibility is the point.

Weight rationale:
- ICD-10 (0.30): Primary structured ontology. Exact code match is strong evidence.
- SNOMED-CT (0.30): Second independent ontology. Confirms the concept exists
  in a different knowledge system.
- Source text grounding (0.20): Checks that the entity actually appears in the
  input text. Prevents false positive extractions where the LLM invents entities.
- LLM self-reported confidence (0.10): Weakest signal because the LLM is the
  system being audited. Its own confidence estimate is the least trustworthy input.
- Bonus (0.10): Awarded when both ontologies confirm AND the entity is grounded
  in source text. This rewards convergent evidence.
"""

import re

from rapidfuzz import fuzz

WEIGHT_ICD = 0.30
WEIGHT_SNOMED = 0.30
WEIGHT_SOURCE = 0.20
WEIGHT_LLM = 0.10
WEIGHT_BONUS = 0.10

CONFIDENCE_MAP = {"high": 1.0, "medium": 0.6, "low": 0.3}

# Threshold for fuzzy matching entity mentions against source text
FUZZY_THRESHOLD = 70

# Entity types no configured ontology covers: ICD-10-CM codes diagnoses and the
# SNOMED fallback table holds diseases only. If the model proposes a code for one
# of these it is still verified; with no code there is nothing to check.
NON_DIAGNOSTIC_TYPES = {"procedure", "medication", "anatomy", "other"}

# Description-consistency check: words that carry no distinguishing meaning in ICD descriptions.
_DESCRIPTION_STOPWORDS = {"of", "the", "and", "or", "in", "due", "to", "by",
                          "unspecified", "specified", "other", "nos", "nec", "organism"}
# An exact code match is inconsistent when this share of the official description is unexplained.
MISMATCH_FRACTION = 0.5

# A mention that is itself an ICD-10 code (for example "G30.9") is a code echoed from the
# text, not a clinical term; there is nothing to ground it against.
_ICD_CODE_PATTERN = re.compile(r"^[A-TV-Z][0-9][0-9AB](\.[0-9A-Z]{1,4})?$", re.IGNORECASE)


def _text(value):
    return value if isinstance(value, str) else ""


def _id_text(value):
    """A model-supplied concept ID as a string, or "" when absent or not a plain ID."""
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        return ""
    return str(value).strip()


def _content_tokens(text):
    text = re.sub(r"'s\b", "", _text(text).lower().replace("\u2019", "'"))
    return set(re.findall(r"[a-z0-9]+", text)) - _DESCRIPTION_STOPWORDS


def description_consistency(entity, icd_result):
    """
    Check the model's own description of a code against the official description.

    Returns None when there is nothing to compare. Otherwise returns
    {"consistent": bool, "unexplained": [terms]}. Official terms are "explained"
    if they appear in the model's description or in the text mention. A digit
    that is unexplained (Type 1 vs Type 2) or at least half of the official
    terms being unexplained makes the pair inconsistent.

    This is a self-consistency check, not independent evidence that the code fits
    the mention: a model that gives a wrong code together with that code's true
    description passes. It is meant for exact matches only. Measured in
    evidence/54 and evidence/55: no false flags on 25 correct entities, 4 of 4
    wrong probe codes caught, ~95% of cross-category and ~62% of same-category
    synthetic swaps caught.
    """
    official = _content_tokens(icd_result.get("description"))
    claimed = _text(entity.get("icd10_description")).strip()
    if not official or not claimed:
        return None
    explained = _content_tokens(claimed) | _content_tokens(entity.get("text_mention"))
    unexplained = official - explained
    conflict = any(token.isdigit() for token in unexplained)
    return {
        "consistent": not (conflict or len(unexplained) / len(official) >= MISMATCH_FRACTION),
        "unexplained": sorted(unexplained),
    }


def score_entity(entity, icd_result, snomed_result, source_text):
    """
    Compute a confidence score for a single verified entity.

    Arguments:
        entity: dict from Claude extraction (text_mention, icd10_code, confidence, etc.)
        icd_result: dict from ICDLookup.lookup()
        snomed_result: dict from SNOMEDClient.verify_term()
        source_text: the original input text

    Returns:
        dict with score (0.0-1.0), status label, and detailed evidence breakdown.
    """
    evidence = {}

    # Signal 1: ICD-10 verification
    icd_score = 0.0
    if icd_result.get("found"):
        match_type = icd_result.get("match_type", "")
        if match_type == "exact":
            icd_score = 1.0
            evidence["icd10"] = "exact match"
            consistency = description_consistency(entity, icd_result)
            if consistency is not None and not consistency["consistent"]:
                icd_score = 0.0
                evidence["icd10"] = "code exists but official description disagrees with the model's description"
                evidence["description_check"] = "mismatch (unexplained terms: " + ", ".join(consistency["unexplained"]) + ")"
        elif match_type == "parent":
            icd_score = 0.6
            evidence["icd10"] = f"parent match ({icd_result.get('code', '')})"
        elif match_type == "category":
            icd_score = 0.6
            evidence["icd10"] = f"category code ({icd_result.get('subcode_count', 0)} more specific codes)"
        else:
            icd_score = 0.8
            evidence["icd10"] = "found"
    else:
        evidence["icd10"] = "not found"

    # Signal 2: SNOMED-CT verification
    snomed_score = 0.0
    if snomed_result.get("found"):
        snomed_score = 1.0
        preferred = snomed_result.get("preferred_term", "")
        concept_id = snomed_result.get("conceptId", "")
        evidence["snomed"] = f"confirmed ({concept_id}: {preferred})"
        claimed_id = _id_text(entity.get("snomed_concept_id"))
        if claimed_id and concept_id and claimed_id != str(concept_id):
            snomed_score = 0.6
            evidence["concept_id_check"] = f"model gave {claimed_id}, matched concept is {concept_id}"
    else:
        evidence["snomed"] = "not found"

    # Signal 3: Source text grounding
    source_score = 0.0
    mention = entity.get("text_mention", "")
    if mention and source_text:
        ratio = fuzz.partial_ratio(mention.lower(), source_text.lower())
        if ratio >= FUZZY_THRESHOLD:
            source_score = 1.0
            evidence["source_grounding"] = f"found in text (match: {ratio}%)"
        else:
            source_score = 0.0
            evidence["source_grounding"] = f"weak match ({ratio}%)"
    else:
        evidence["source_grounding"] = "no text to compare"

    # Signal 4: LLM self-reported confidence (weakest signal)
    llm_conf_raw = entity.get("confidence", "low")
    llm_score = CONFIDENCE_MAP.get(llm_conf_raw, 0.3)
    evidence["llm_confidence"] = llm_conf_raw

    # Bonus: convergent evidence from multiple sources
    bonus = 0.0
    if icd_score >= 0.8 and snomed_score >= 0.8 and source_score >= 0.8:
        bonus = 1.0
        evidence["convergent_bonus"] = "all three verification sources agree"

    # Weighted sum
    total = (
        WEIGHT_ICD * icd_score
        + WEIGHT_SNOMED * snomed_score
        + WEIGHT_SOURCE * source_score
        + WEIGHT_LLM * llm_score
        + WEIGHT_BONUS * bonus
    )
    total = min(total, 1.0)
    total = round(total, 2)

    # Status label
    status = _assign_status(icd_score, snomed_score, total)
    if status == "Grounded" and source_score < 0.8:
        status = "Partial"
        evidence["status_note"] = "capped at Partial: entity not found in the source text"
    evidence["status"] = status

    return {
        "score": total,
        "status": status,
        "evidence": evidence,
        "signal_breakdown": {
            "icd10": round(WEIGHT_ICD * icd_score, 3),
            "snomed": round(WEIGHT_SNOMED * snomed_score, 3),
            "source": round(WEIGHT_SOURCE * source_score, 3),
            "llm": round(WEIGHT_LLM * llm_score, 3),
            "bonus": round(WEIGHT_BONUS * bonus, 3),
        },
    }


def _assign_status(icd_score, snomed_score, total):
    """
    Assign a human-readable status label.

    Grounded: both ICD-10 and SNOMED confirm the entity.
    Partial: one ontology confirms, or parent code match.
    Ungrounded: neither ontology confirms.
    """
    if icd_score >= 0.8 and snomed_score >= 0.8:
        return "Grounded"
    if icd_score >= 0.6 or snomed_score >= 0.6:
        return "Partial"
    return "Ungrounded"


def is_code_echo(entity):
    """True when the mention is itself an ICD-10 code string rather than a clinical term."""
    mention = entity.get("text_mention")
    return isinstance(mention, str) and bool(_ICD_CODE_PATTERN.match(mention.strip()))


def is_not_verifiable(entity):
    """True when no ontology check applies: a code echoed as a mention, or a
    non-diagnostic entity with no proposed code."""
    if is_code_echo(entity):
        return True
    return entity.get("entity_type") in NON_DIAGNOSTIC_TYPES and not entity.get("icd10_code")


def score_not_verifiable(entity, source_text):
    """
    Describe an entity that no configured ontology can check.

    The score is None because a number would imply a verification that did not
    happen. Source grounding and the model's own confidence are still reported.
    """
    mention = entity.get("text_mention", "")
    ratio = fuzz.partial_ratio(mention.lower(), source_text.lower()) if mention and source_text else 0
    grounded = ratio >= FUZZY_THRESHOLD
    llm_conf_raw = entity.get("confidence", "low")
    note = ("mention is an ICD-10 code string, not a clinical term; nothing to ground it against"
            if is_code_echo(entity)
            else f"no configured ontology covers entity type '{entity.get('entity_type')}'")
    evidence = {
        "icd10": "not applicable",
        "snomed": "not applicable",
        "source_grounding": f"found in text (match: {ratio}%)" if grounded else f"weak match ({ratio}%)",
        "llm_confidence": llm_conf_raw,
        "status": "Not verifiable",
        "note": note,
    }
    return {
        "score": None,
        "status": "Not verifiable",
        "evidence": evidence,
        "signal_breakdown": {
            "icd10": 0.0,
            "snomed": 0.0,
            "source": round(WEIGHT_SOURCE * (1.0 if grounded else 0.0), 3),
            "llm": round(WEIGHT_LLM * CONFIDENCE_MAP.get(llm_conf_raw, 0.3), 3),
            "bonus": 0.0,
        },
    }


def status_emoji(status):
    """Return a plain text indicator for each status level."""
    # Using text markers instead of emoji per code style guidelines
    if status == "Grounded":
        return "[OK]"
    if status == "Partial":
        return "[??]"
    if status == "Not verifiable":
        return "[--]"
    return "[XX]"
