"""Ticket workflow: mask, classify, draft, validate, check safety, then show or fall back."""

import json
import os

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app import bedrock_client, safety
from app.pii import mask_pii
from app.validation import validate_draft

CATEGORIES = {"billing", "delivery", "service", "technical"}
MAX_MESSAGE_CHARS = 2_000
AWS_ERRORS = (BotoCoreError, ClientError)
FALLBACK_MESSAGE = "No draft is available. Please read the ticket and reply to the customer yourself."


def create_classifier_client():
    return boto3.client(
        "sagemaker-runtime",
        region_name=os.getenv("AWS_REGION", "ap-south-1"),
        config=bedrock_client.CLIENT_CONFIG,
    )


def classify(client, masked_message):
    response = client.invoke_endpoint(
        EndpointName=os.getenv("WORKSHOP_STACK") or "ticket-assistant",
        ContentType="application/json",
        Body=json.dumps({"message": masked_message}),
    )
    result = json.loads(response["Body"].read())
    if not isinstance(result, dict) or result.get("category") not in CATEGORIES:
        raise ValueError("the classifier returned an unknown category")
    return {"category": result["category"], "score": result.get("score"),
            "modelVersion": result.get("modelVersion")}


def fallback(masked_message, prediction, reason, detail):
    """Withhold the draft but keep what is already known, for a person to handle."""
    return {
        "status": "HUMAN_REVIEW_REQUIRED",
        "reason": reason,
        "detail": detail,
        "maskedMessage": masked_message,
        **prediction,
        "message": FALLBACK_MESSAGE,
    }


def error_name(error):
    """Name an AWS error without exposing its full text."""
    if isinstance(error, ClientError):
        return error.response["Error"]["Code"]
    return type(error).__name__


def draft_reply(client, masked_message, category):
    """Ask for a draft, and ask once more if the output is invalid."""
    previous_error = None
    for _ in range(2):
        text, stop_reason = bedrock_client.request_draft(
            client, masked_message, category, previous_error)
        try:
            return validate_draft(text, stop_reason)
        except ValueError as error:
            previous_error = error
    raise previous_error


def handle_ticket(message, customer_name="", classifier=None, bedrock=None, demo_draft=None):
    """Process one ticket. AWS failures never raise; they return a fallback.

    demo_draft replaces the model's draft, to demonstrate the guardrail with a fixed text.
    """
    if not isinstance(message, str) or not message.strip():
        raise ValueError("the message must not be empty")
    if len(message) > MAX_MESSAGE_CHARS:
        raise ValueError(f"the message must be at most {MAX_MESSAGE_CHARS} characters")

    masked = mask_pii(message.strip(), customer_name)

    try:
        prediction = classify(classifier or create_classifier_client(), masked)
    except (*AWS_ERRORS, ValueError) as error:
        unknown = {"category": "unknown", "score": None, "modelVersion": None}
        return fallback(masked, unknown, "CLASSIFIER_UNAVAILABLE", error_name(error))

    try:
        bedrock = bedrock or bedrock_client.create_client()
        draft = demo_draft or draft_reply(bedrock, masked, prediction["category"])
    except AWS_ERRORS as error:
        return fallback(masked, prediction, "FOUNDATION_MODEL_UNAVAILABLE", error_name(error))
    except ValueError as error:
        return fallback(masked, prediction, "INVALID_MODEL_OUTPUT", str(error))

    # Fail closed: if the check cannot run, the draft is withheld.
    try:
        blocked_by = safety.check_draft(bedrock, draft)
    except (*AWS_ERRORS, ValueError) as error:
        return fallback(masked, prediction, "SAFETY_CHECK_UNAVAILABLE", error_name(error))
    if blocked_by:
        return fallback(masked, prediction, "GUARDRAIL_INTERVENED", ", ".join(blocked_by))

    return {
        "status": "DRAFT_READY_FOR_AGENT_REVIEW",
        "maskedMessage": masked,
        **prediction,
        **draft,
    }
