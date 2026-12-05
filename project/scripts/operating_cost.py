"""Operating cost per report, per journey and per 1,000 users a month (no model calls).

    python scripts/operating_cost.py            # prints the Markdown used in PROJECT_DETAILS.md

Measured inputs are read from the recorded evidence; everything else is an
assumption named in ASSUMPTIONS and printed with the result. Change an
assumption here, re-run, and paste the output.
"""

import json
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = PROJECT_ROOT / "docs" / "evidence"

# Groq list prices. gpt-oss-20b: third-party price trackers, latest checked
# 2026-11-19 (Groq's own page not read directly). Whisper: Groq's pricing page.
PRICES = {
    "usd_per_million_input": 0.075,
    "usd_per_million_output": 0.30,
    "whisper_usd_per_audio_hour": 0.111,
    "whisper_min_billed_seconds": 10,
    "checked": "2026-12-04",
}

ASSUMPTIONS = {
    "reports_per_user_month": 1,
    "journeys_per_user_month": 40,          # about two a working day
    "share_non_english": 0.2,               # Sinhala or Tamil reports, translated
    "share_voice": 0.2,
    "voice_seconds": 60,
    "prep_output_tokens_per_call": 200,     # measured analysis calls: median 151-219 out
    "route_output_share": 0.15,             # route tokens are not split; analysis runs were 15% output
    "share_journeys_with_model_advice": 1.0,  # upper bound; single-route and zero-exposure skip the model
}

# Preparation calls are not measured. Input tokens are each prompt's length
# plus the average eval report, at 3.8 characters per token: the measured
# classifier (540 tokens) and assessor (1,784) calls run at 3.7 and 4.0.
PREP_INPUT_TOKENS = {
    "NAME_REDACTION": 260,       # every report
    "INTEGRITY_CONTEXT": 415,    # every report
    "LANGUAGE_CLASSIFICATION": 215,  # when the language heuristic is unsure; assumed for non-English only
    "TRANSLATION": 215,          # non-English only
}


def usd(prompt, completion):
    return (prompt * PRICES["usd_per_million_input"] + completion * PRICES["usd_per_million_output"]) / 1e6


def main():
    # The default pipeline since 2026-12-05: classifier, assessor and verifier, no critic.
    full = json.loads((EVIDENCE / "diagnosis" / "heldout_final_r1" / "handoff_pipeline.json").read_text(encoding="utf-8"))
    used, n = full["call_metrics"], full["case_count"]
    analysis_in, analysis_out = used["prompt_tokens"] / n, used["completion_tokens"] / n
    route = json.loads((EVIDENCE / "diagnosis" / "followup_route_probe" / "route_eval.json").read_text(encoding="utf-8"))
    route_tokens = {system: data["tokens"] / data["scenarios"] for system, data in route["summary"].items()}
    a = ASSUMPTIONS
    out_tokens = a["prep_output_tokens_per_call"]

    analysis = usd(analysis_in, analysis_out)
    prep_always = sum(usd(PREP_INPUT_TOKENS[k], out_tokens) for k in ("NAME_REDACTION", "INTEGRITY_CONTEXT"))
    prep_translation = sum(usd(PREP_INPUT_TOKENS[k], out_tokens) for k in ("LANGUAGE_CLASSIFICATION", "TRANSLATION"))
    voice = max(a["voice_seconds"], PRICES["whisper_min_billed_seconds"]) / 3600 * PRICES["whisper_usd_per_audio_hour"]
    english_text = analysis + prep_always
    non_english_text = english_text + prep_translation
    blended = english_text + a["share_non_english"] * prep_translation + a["share_voice"] * voice

    def route_usd(tokens):
        share = a["route_output_share"]
        return usd(tokens * (1 - share), tokens * share)

    journey_single = route_usd(route_tokens["single_agent"])
    journey_multi = route_usd(route_tokens["multi_agent"])
    journey_multi_high = route_usd(8000)  # the top of the 5-8K range seen in route runs

    users = 1000
    reports_month = users * a["reports_per_user_month"] * blended
    journeys = users * a["journeys_per_user_month"] * a["share_journeys_with_model_advice"]

    def money(value, digits=5):
        return f"${value:.{digits}f}"

    print(f"""| Item | Tokens or units | Cost (USD) | Basis |
|---|---|---:|---|
| Incident analysis, per report | {analysis_in:.0f} in / {analysis_out:.0f} out, {used['call_count'] / n:.1f} calls | {money(analysis)} | **Measured**: `handoff_pipeline` (live configuration) run {full['generated_at'][:10]}, 1 run, {n} held-out cases, retries and rate-limited attempts included |
| Preparation: name redaction + context extraction | ~{PREP_INPUT_TOKENS['NAME_REDACTION'] + PREP_INPUT_TOKENS['INTEGRITY_CONTEXT']} in / ~{2 * out_tokens} out, 2 calls | {money(prep_always)} | **Estimated** from prompt length; not measured |
| Preparation: language detection + translation | ~{PREP_INPUT_TOKENS['LANGUAGE_CLASSIFICATION'] + PREP_INPUT_TOKENS['TRANSLATION']} in / ~{2 * out_tokens} out, 2 calls | {money(prep_translation)} | **Estimated**; Sinhala and Tamil reports only |
| Voice transcription | {a['voice_seconds']} s of audio | {money(voice)} | Groq Whisper Large V3 list price; 10 s minimum per request |
| **English text report** | | **{money(english_text)}** | analysis + preparation |
| **Sinhala or Tamil text report** | | **{money(non_english_text)}** | + translation |
| **Average report** | | **{money(blended)}** | {a['share_non_english']:.0%} non-English, {a['share_voice']:.0%} voice |
| Journey, single-agent route advice | {route_tokens['single_agent']:.0f} tokens, 1 call | {money(journey_single)} | **Measured**: 1 route scenario, committed 2026-12-03; tokens not split in/out, {a['route_output_share']:.0%} output assumed |
| **Journey, route advice + audit (multi-agent)** | {route_tokens['multi_agent']:.0f} tokens, 2 calls | **{money(journey_multi)}** | **Measured**: same single scenario |
| Journey, upper range | 8,000 tokens | {money(journey_multi_high)} | Top of the 5-8K per scenario seen in route runs |

**Per 1,000 users a month**

| Configuration | Reports | Journeys | Total (USD) |
|---|---:|---:|---:|
| Defaults (route advice off) | {money(reports_month, 2)} | $0.00 | **{money(reports_month, 2)}** |
| Route advice on, single agent | {money(reports_month, 2)} | {money(journeys * journey_single, 2)} | **{money(reports_month + journeys * journey_single, 2)}** |
| Route advice + audit on | {money(reports_month, 2)} | {money(journeys * journey_multi, 2)} | **{money(reports_month + journeys * journey_multi, 2)}** |
| Route advice + audit, 8K-token journeys | {money(reports_month, 2)} | {money(journeys * journey_multi_high, 2)} | **{money(reports_month + journeys * journey_multi_high, 2)}** |

Assumptions: {', '.join(f'`{k}` = {v}' for k, v in ASSUMPTIONS.items())}. Prices: ${PRICES['usd_per_million_input']} / ${PRICES['usd_per_million_output']} per 1M input/output tokens for `openai/gpt-oss-20b`, ${PRICES['whisper_usd_per_audio_hour']} per audio hour for Whisper Large V3 (checked {PRICES['checked']}).""")


if __name__ == "__main__":
    main()
