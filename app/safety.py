"""Check a draft with Amazon Bedrock Guardrails before an agent sees it."""

import os


def check_draft(client, draft):
    """Return the names of the policies that blocked the draft. An empty list means safe.

    Raises ValueError if no guardrail is configured, so that nothing is shown unchecked.
    """
    guardrail_id = os.getenv("BEDROCK_GUARDRAIL_ID")
    version = os.getenv("BEDROCK_GUARDRAIL_VERSION")
    if not guardrail_id or not version:
        raise ValueError("BEDROCK_GUARDRAIL_ID and BEDROCK_GUARDRAIL_VERSION are not set")
    response = client.apply_guardrail(
        guardrailIdentifier=guardrail_id,
        guardrailVersion=version,
        source="OUTPUT",
        content=[{"text": {"text": draft["summary"]}}, {"text": {"text": draft["suggestedReply"]}}],
    )
    if response["action"] == "NONE":
        return []
    # Return only the policy names. The matched text can contain personal data.
    names = set()
    for assessment in response.get("assessments", []):
        for item in assessment.get("contentPolicy", {}).get("filters", []):
            names.add(item["type"])
        for item in assessment.get("sensitiveInformationPolicy", {}).get("piiEntities", []):
            names.add(item["type"])
    return sorted(names) or ["UNSPECIFIED"]
