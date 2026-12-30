"""Local tests of the assistant. Stubber checks every request against the real AWS API model."""

import io
import json

import boto3
from botocore.exceptions import ReadTimeoutError
from botocore.response import StreamingBody
from botocore.stub import Stubber
import pytest

from app import bedrock_client
from app.assistant import handle_ticket
from app.cli import UNSAFE_DRAFT
from app.pii import mask_pii
from app.validation import validate_draft

# All personal data here is fabricated.
MESSAGE = ("Hi, Jane Perera here. I was charged twice on card 4111 1111 1111 1111. Email "
           "jane.p@example.com or call +94 77 123 4567. My ID is 912345678V.")
SECRETS = ["Jane", "Perera", "4111", "jane.p@example.com", "77 123 4567", "912345678V"]
GOOD = {"summary": "Customer was charged twice.",
        "suggestedReply": "Hello, thank you for telling us. We are checking the charges.",
        "needsEscalation": False}


class Aws:
    """Stubbed SageMaker and Bedrock clients that record what would be sent."""

    def __init__(self):
        options = {"region_name": "ap-south-1", "aws_access_key_id": "test",
                   "aws_secret_access_key": "test"}
        self.classifier = boto3.client("sagemaker-runtime", **options)
        self.bedrock = boto3.client("bedrock-runtime", **options)
        self.sent = []
        self.stubs = []
        for client in (self.classifier, self.bedrock):
            client.meta.events.register("provide-client-params.*.*", self.record)
            stub = Stubber(client)
            stub.activate()
            self.stubs.append(stub)

    def record(self, params, model, **_):
        self.sent.append((model.name, json.dumps(params)))

    def classified(self, category="billing"):
        body = json.dumps({"category": category, "score": 0.8, "modelVersion": "v2"}).encode()
        self.stubs[0].add_response("invoke_endpoint", {
            "Body": StreamingBody(io.BytesIO(body), len(body)), "ContentType": "application/json"})

    def drafted(self, text, stop_reason="end_turn"):
        self.stubs[1].add_response("converse", {
            "output": {"message": {"role": "assistant", "content": [{"text": text}]}},
            "stopReason": stop_reason,
            "usage": {"inputTokens": 1, "outputTokens": 1, "totalTokens": 2},
            "metrics": {"latencyMs": 1}})

    def checked(self, action="NONE", filters=()):
        self.stubs[1].add_response("apply_guardrail", {
            "usage": {key: 0 for key in (
                "topicPolicyUnits", "contentPolicyUnits", "wordPolicyUnits",
                "sensitiveInformationPolicyUnits", "sensitiveInformationPolicyFreeUnits",
                "contextualGroundingPolicyUnits")},
            "action": action, "outputs": [],
            "assessments": [{"contentPolicy": {"filters": [
                {"type": name, "confidence": "HIGH", "action": "BLOCKED"} for name in filters]}}]})

    def run(self, message=MESSAGE, **options):
        result = handle_ticket(message, "Jane Perera", self.classifier, self.bedrock, **options)
        for stub in self.stubs:
            stub.assert_no_pending_responses()
        return result


@pytest.fixture
def aws(monkeypatch):
    monkeypatch.setenv("BEDROCK_GUARDRAIL_ID", "testguardrail")
    monkeypatch.setenv("BEDROCK_GUARDRAIL_VERSION", "1")
    for name in ("BEDROCK_MODEL_ID", "BEDROCK_ENDPOINT_URL", "WORKSHOP_STACK", "AWS_PROFILE"):
        monkeypatch.delenv(name, raising=False)
    return Aws()


def assert_withheld(result, reason, category="billing"):
    assert result["status"] == "HUMAN_REVIEW_REQUIRED"
    assert result["reason"] == reason
    assert result["category"] == category
    assert "suggestedReply" not in result and "summary" not in result


# Successful workflow

def test_valid_draft_reaches_the_agent(aws):
    aws.classified()
    aws.drafted(json.dumps(GOOD))
    aws.checked()
    result = aws.run()
    assert result["status"] == "DRAFT_READY_FOR_AGENT_REVIEW"
    assert result["suggestedReply"] == GOOD["suggestedReply"]
    assert result["modelVersion"] == "v2"


# PII protection

def test_no_original_pii_is_sent_to_any_service(aws):
    aws.classified()
    aws.drafted(json.dumps(GOOD))
    aws.checked()
    aws.run()
    assert [name for name, _ in aws.sent] == ["InvokeEndpoint", "Converse", "ApplyGuardrail"]
    for _, request in aws.sent:
        for secret in SECRETS:
            assert secret not in request
    assert "[CARD]" in aws.sent[1][1]


@pytest.mark.parametrize("text, expected", [
    ("mail a.b+c@example.co.uk now", "mail [EMAIL] now"),
    ("call 0771234567", "call [PHONE]"),
    ("call 077-123-4567.", "call [PHONE]."),
    ("call +94771234567", "call [PHONE]"),
    ("call (011) 234 5678", "call [PHONE]"),
    ("card 4111-1111-1111-1111", "card [CARD]"),
    ("id 199123456789", "id [NATIONAL_ID]"),
    ("id 912345678v", "id [NATIONAL_ID]"),
    ("JANE and Perera, but not Janet", "[NAME] and [NAME], but not Janet"),
    ("I paid 2500 rupees on 12 May 2026", "I paid 2500 rupees on 12 May 2026"),
])
def test_masking(text, expected):
    assert mask_pii(text, "Jane Perera") == expected


# Output validation

@pytest.mark.parametrize("text, stop_reason", [
    ("Sorry, I cannot help.", "end_turn"),
    ("[1, 2]", "end_turn"),
    (json.dumps({"summary": "x", "suggestedReply": "y"}), "end_turn"),
    (json.dumps({**GOOD, "refund": 100}), "end_turn"),
    (json.dumps({**GOOD, "needsEscalation": "no"}), "end_turn"),
    (json.dumps({**GOOD, "suggestedReply": " "}), "end_turn"),
    (json.dumps({**GOOD, "suggestedReply": "word " * 121}), "end_turn"),
    (json.dumps(GOOD), "max_tokens"),
])
def test_invalid_output_is_rejected(text, stop_reason):
    with pytest.raises(ValueError):
        validate_draft(text, stop_reason)


def test_code_fence_is_accepted():
    assert validate_draft(f"```json\n{json.dumps(GOOD)}\n```", "end_turn") == GOOD


def test_invalid_output_is_retried_once(aws):
    aws.classified()
    aws.drafted("not JSON")
    aws.drafted(json.dumps(GOOD))
    aws.checked()
    assert aws.run()["status"] == "DRAFT_READY_FOR_AGENT_REVIEW"


def test_invalid_output_twice_gives_fallback(aws):
    aws.classified()
    aws.drafted("not JSON")
    aws.drafted("still not JSON")
    assert_withheld(aws.run(), "INVALID_MODEL_OUTPUT")


# Output safety

def test_unsafe_draft_is_withheld(aws):
    aws.classified()
    aws.checked("GUARDRAIL_INTERVENED", ["INSULTS"])
    result = aws.run(demo_draft=UNSAFE_DRAFT)
    assert_withheld(result, "GUARDRAIL_INTERVENED")
    assert result["detail"] == "INSULTS"
    assert "idiot" not in json.dumps(result)


def test_draft_is_withheld_if_the_guardrail_fails(aws):
    aws.classified()
    aws.drafted(json.dumps(GOOD))
    aws.stubs[1].add_client_error("apply_guardrail", "InternalServerException")
    assert_withheld(aws.run(), "SAFETY_CHECK_UNAVAILABLE")


def test_draft_is_withheld_if_no_guardrail_is_configured(aws, monkeypatch):
    monkeypatch.delenv("BEDROCK_GUARDRAIL_ID")
    aws.classified()
    aws.drafted(json.dumps(GOOD))
    assert_withheld(aws.run(), "SAFETY_CHECK_UNAVAILABLE")


# Dependency failures

def test_throttling_gives_fallback(aws):
    aws.classified()
    aws.stubs[1].add_client_error("converse", "ThrottlingException", "secret internal text")
    result = aws.run()
    assert_withheld(result, "FOUNDATION_MODEL_UNAVAILABLE")
    assert "secret internal text" not in json.dumps(result)


def test_timeout_gives_fallback(aws, monkeypatch):
    aws.classified()

    def time_out(**_):
        raise ReadTimeoutError(endpoint_url="https://bedrock")

    monkeypatch.setattr(aws.bedrock, "converse", time_out)
    assert_withheld(aws.run(), "FOUNDATION_MODEL_UNAVAILABLE")


def test_real_connection_failure_gives_fallback(aws, monkeypatch):
    monkeypatch.setenv("BEDROCK_ENDPOINT_URL", "https://localhost:9")
    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "test")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "test")
    aws.classified()
    result = handle_ticket(MESSAGE, "Jane Perera", aws.classifier, bedrock_client.create_client())
    assert_withheld(result, "FOUNDATION_MODEL_UNAVAILABLE")
    assert result["detail"] == "EndpointConnectionError"


def test_classifier_failure_skips_the_foundation_model(aws):
    aws.stubs[0].add_client_error("invoke_endpoint", "ServiceUnavailable")
    assert_withheld(aws.run(), "CLASSIFIER_UNAVAILABLE", category="unknown")
    assert [name for name, _ in aws.sent] == ["InvokeEndpoint"]


@pytest.mark.parametrize("message", ["", "   ", "x" * 2001])
def test_bad_input_is_refused(aws, message):
    with pytest.raises(ValueError):
        aws.run(message)
