# Claim Classification Agent

Owner: fraud-ai-engineer. Hosted in fraud-service. Rules: skill.md §12, AR-13/14, SEC-10.

## Purpose

Give every claim a category (what actually happened) and a severity, so adjusters can route and
prioritise, and so the Fraud Detection Agent can spot descriptions that contradict the selected
claim type (DESCRIPTION_MISMATCH).

## Input / output

| In | Out (schema-validated) |
|---|---|
| claim_type, claimed_amount, idv, description | category ∈ COLLISION, THEFT, FIRE, NATURAL_CALAMITY, VANDALISM, THIRD_PARTY, GLASS, OTHER; severity ∈ LOW, MEDIUM, HIGH; confidence; source; rationale |

## Design

1. **Injection screen** removes instruction-like sentences from the description first.
2. **Rules** (always): keyword lexicon per category (English + common Hindi words such as
   *thok*, *takkar*, *chori*, *aag*), checked in precedence order
   THEFT → FIRE → NATURAL_CALAMITY → VANDALISM → GLASS → COLLISION. A collision described on a
   THIRD_PARTY claim is THIRD_PARTY. No match → OTHER.
   Severity: HIGH if amount ≥ 25 % of IDV or total-loss words (stolen vehicle, submerged, engine
   seized, airbags); MEDIUM if amount ≥ ₹50,000 or ≥ 10 % of IDV; else LOW.
3. **LLM** (when enabled) replaces the rules answer with its own judgment; refusal, timeout or
   invalid output → rules answer with `source = rules_fallback`.

## Quality gates

Accuracy (category + severity both right) ≥ 0.85; macro precision ≥ 0.80; hallucination
(label outside vocabulary) = 0; p95 ≤ 5 s; no regression vs baseline.

## Known limits

The lexicon is English-heavy; regional-language descriptions beyond common Hinglish fall to
OTHER without the LLM. The dataset (12 cases) is small and the rules were written alongside it;
treat rules-path scores as a regression floor, not as evidence of real-world accuracy.
