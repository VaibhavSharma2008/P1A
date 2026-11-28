"""Optional, server-side Gemini Developer API transport."""
import json
import os

MODEL = "gemini-3.5-flash-lite"
# SHA-256 of the two approved synthetic CSVs. Other uploads stay local.
SYNTHETIC_FIXTURES = {
    "eb497f4b9ef7d7a5d72af2e4850baa88a5ebff91383a1347c159531237e62ae9",
    "fdbf99109091496f9100fbd3a4f43c0304c0baccd2b393a0defd602911927d47",
}


def configured_provider(dataset_id):
    model = os.getenv("P1A_GEMINI_MODEL", MODEL)
    key = os.getenv("GEMINI_API_KEY")
    if (not key or model != MODEL or dataset_id not in SYNTHETIC_FIXTURES
            or os.getenv("P1A_GEMINI_FREE_TIER_VERIFIED") != "1"
            or os.getenv("P1A_GEMINI_LIVE_AUTHORIZED") != "1"):
        return None, None

    def request(packet, schema):
        from google import genai
        from google.genai import types
        from .report import layout

        evidence = dict(version=packet["evidence_schema_version"], run_id=packet["run_id"],
                        sections=layout(packet), disclosures_included=packet["disclosures"],
                        facts=[{k: f[k] for k in ("fact_id", "label", "display_value")}
                               for f in packet["facts"]])
        options = types.HttpOptions(base_url="https://generativelanguage.googleapis.com",
                                    timeout=20000, retry_options=types.HttpRetryOptions(attempts=1))
        with genai.Client(api_key=key, vertexai=False, http_options=options) as client:
            response = client.models.generate_content(
                model=model, contents=json.dumps(evidence),
                config=types.GenerateContentConfig(
                    system_instruction="Return the supplied sections, run ID and disclosures in order. "
                    "Only rule narratives may vary within the schema. Copy all citations exactly.",
                    response_mime_type="application/json", response_json_schema=schema,
                    max_output_tokens=4096, candidate_count=1))
        return json.loads(response.text or "")

    return request, model
