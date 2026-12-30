"""Local proof that a model below the evaluation criteria cannot be registered."""

import json
import os
from pathlib import Path
import subprocess
import sys

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "src"))
from gate import check, load_gate  # noqa: E402


def train_and_evaluate(data, folder):
    """Run the same training and evaluation scripts that SageMaker runs."""
    archive = folder / "model.tar.gz"
    report = folder / "evaluation.json"
    environment = {
        **os.environ,
        "WORKSHOP_DATA_PATH": str(data),
        "WORKSHOP_MODEL_DIR": str(folder / "work"),
        "WORKSHOP_ARCHIVE_PATH": str(archive),
        "WORKSHOP_MODEL_VERSION": "local-test",
        "WORKSHOP_EVALUATE_SEPARATELY": "true",
    }
    subprocess.run([sys.executable, ROOT / "src/train.py"], env=environment, check=True)
    subprocess.run(
        [sys.executable, ROOT / "src/evaluate.py",
         "--model", archive, "--data", data, "--report", report], check=True)
    return report


@pytest.fixture(scope="module")
def weak_report(tmp_path_factory):
    return train_and_evaluate(
        ROOT / "tests/fixtures/complaints_small.csv", tmp_path_factory.mktemp("weak"))


@pytest.fixture(scope="module")
def good_report(tmp_path_factory):
    return train_and_evaluate(ROOT / "data/complaints.csv", tmp_path_factory.mktemp("good"))


@pytest.fixture(scope="module")
def steps():
    output = subprocess.run(
        [sys.executable, ROOT / "scripts/pipeline-definition.py", "bucket", "s3://bucket/data.csv",
         "training-image", "serving-image", "role", "group", "v1", "ml.t3.medium", "ml.t2.medium"],
        capture_output=True, text=True, check=True).stdout
    return {step["Name"]: step for step in json.loads(output)["Steps"]}


def pipeline_branch(steps, report):
    """Apply the conditions in the pipeline definition and return the steps that would run."""
    gate = steps["QualityGate"]["Arguments"]
    passed = True
    for condition in gate["Conditions"]:
        assert condition["Type"] == "GreaterThanOrEqualTo"
        value = report
        for key in condition["LeftValue"]["Std:JsonGet"]["Path"].split("."):
            value = value[key]
        passed = passed and value >= condition["RightValue"]
    return [step["Type"] for step in gate["IfSteps" if passed else "ElseSteps"]]


def test_weak_model_is_rejected(weak_report, steps):
    report = json.loads(weak_report.read_text())
    reasons = check(report, load_gate())
    print("\n".join(reasons))
    # The average looks good enough. Only the per-category criterion finds the problem.
    assert report["multiclass_classification_metrics"]["macro_f1"]["value"] >= 0.75
    assert any("billing" in reason for reason in reasons)
    assert pipeline_branch(steps, report) == ["Fail"]


def test_gate_command_blocks_weak_model(weak_report):
    result = subprocess.run([sys.executable, ROOT / "src/gate.py", weak_report],
                            capture_output=True, text=True)
    print(result.stderr)
    assert result.returncode == 1
    assert "REJECTED" in result.stderr


def test_good_model_passes(good_report, steps):
    report = json.loads(good_report.read_text())
    print(json.dumps(report, indent=2))
    assert check(report, load_gate()) == []
    assert pipeline_branch(steps, report) == ["RegisterModel"]


def test_pipeline_uses_gate_file_and_registers_only_after_it(steps):
    assert list(steps) == ["TrainModel", "EvaluateModel", "QualityGate"]
    thresholds = {
        c["LeftValue"]["Std:JsonGet"]["Path"].split(".")[1]: c["RightValue"]
        for c in steps["QualityGate"]["Arguments"]["Conditions"]
    }
    assert thresholds == load_gate()
    register = steps["QualityGate"]["Arguments"]["IfSteps"][0]["Arguments"]
    assert register["ModelApprovalStatus"] == "PendingManualApproval"


def test_training_needs_no_training_job_quota(steps):
    assert steps["TrainModel"]["Type"] == "Processing"
    assert steps["EvaluateModel"]["DependsOn"] == ["TrainModel"]
    # The registered model must be the file that training wrote and evaluation read.
    trained = steps["TrainModel"]["Arguments"]["ProcessingOutputConfig"]["Outputs"][0]["S3Output"]["S3Uri"]
    evaluated = steps["EvaluateModel"]["Arguments"]["ProcessingInputs"][0]["S3Input"]["S3Uri"]
    register = steps["QualityGate"]["Arguments"]["IfSteps"][0]["Arguments"]
    assert evaluated["Std:Join"]["Values"] == [*trained["Std:Join"]["Values"], "model.tar.gz"]
    assert register["InferenceSpecification"]["Containers"][0]["ModelDataUrl"] == evaluated
