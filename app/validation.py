"""Check the foundation model's output before anything uses it.

The JSON parsing functions are reused from the Bedrock workshop (src/analyze/app.py).
"""

import json

FIELDS = {"summary", "suggestedReply", "needsEscalation"}
MAX_WORDS = {"summary": 40, "suggestedReply": 120}


def validate_draft(text, stop_reason):
    """Return the validated draft, or raise ValueError."""
    if stop_reason != "end_turn":
        raise ValueError(f"generation did not finish normally: {stop_reason}")
    data = parse_model_json(text)
    if set(data) != FIELDS:
        raise ValueError(f"fields must be exactly {sorted(FIELDS)}")
    if not isinstance(data["needsEscalation"], bool):
        raise ValueError("'needsEscalation' must be a boolean")
    for field, limit in MAX_WORDS.items():
        value = data[field]
        if not isinstance(value, str) or not value.strip():
            raise ValueError(f"'{field}' must be a non-empty string")
        if len(value.split()) > limit:
            raise ValueError(f"'{field}' must be at most {limit} words")
    return {
        "summary": data["summary"].strip(),
        "suggestedReply": data["suggestedReply"].strip(),
        "needsEscalation": data["needsEscalation"],
    }


def parse_model_json(text: str) -> dict:
    if not isinstance(text, str) or not text.strip():
        raise ValueError("Model output must be a non-empty JSON string")

    candidates = [text.strip()]
    fenced = _strip_json_code_fence(text.strip())
    if fenced != candidates[0]:
        candidates.append(fenced)

    embedded = _extract_first_json_object(text)
    if embedded:
        candidates.append(embedded)

    last_error = None
    for candidate in candidates:
        try:
            parsed = json.loads(candidate)
        except json.JSONDecodeError as exc:
            last_error = exc
            continue

        if not isinstance(parsed, dict):
            raise ValueError("Model output JSON must be an object")
        return parsed

    raise ValueError("Model output must contain one valid JSON object") from last_error


def _strip_json_code_fence(text):
    if not text.startswith("```") or not text.endswith("```"):
        return text

    lines = text.splitlines()
    if len(lines) < 3:
        return text

    opening = lines[0].strip().lower()
    if opening not in {"```", "```json"}:
        return text

    return "\n".join(lines[1:-1]).strip()


def _extract_first_json_object(text):
    decoder = json.JSONDecoder()
    for index, char in enumerate(text):
        if char != "{":
            continue

        try:
            _, end_index = decoder.raw_decode(text[index:])
        except json.JSONDecodeError:
            continue

        return text[index : index + end_index]

    return None
