"""Emit the SageMaker Pipelines definition for one workshop release."""

import json
from pathlib import Path
import sys


(
    bucket, dataset_uri, training_image, serving_image, job_role,
    package_group, version, processing_type, serving_type,
) = sys.argv[1:]

GATE = json.loads(
    (Path(__file__).resolve().parents[1] / "config" / "gate.json").read_text(encoding="utf-8")
)


def execution_uri(prefix, *names):
    """Build an S3 path that is unique to one pipeline execution."""
    return {"Std:Join": {
        "On": "/",
        "Values": [f"s3://{bucket}/{prefix}", {"Get": "Execution.PipelineExecutionId"}, *names],
    }}


model_prefix = execution_uri("training-output")
model_uri = execution_uri("training-output", "model.tar.gz")
report_prefix = execution_uri("evaluation-output")
report_uri = execution_uri("evaluation-output", "evaluation.json")


def processing_input(name, uri):
    return {
        "InputName": name,
        "S3Input": {
            "S3Uri": uri,
            "LocalPath": f"/opt/ml/processing/{name}",
            "S3DataType": "S3Prefix",
            "S3InputMode": "File",
            "S3DataDistributionType": "FullyReplicated",
        },
    }


def processing_output(name, uri):
    return {
        "OutputName": name,
        "S3Output": {
            "S3Uri": uri,
            "LocalPath": f"/opt/ml/processing/{name}",
            "S3UploadMode": "EndOfJob",
        },
    }


# Training runs as a Processing job because new accounts can have no training job quota.
training = {
    "Name": "TrainModel",
    "Type": "Processing",
    "Arguments": {
        "RoleArn": job_role,
        "AppSpecification": {
            "ImageUri": training_image,
            "ContainerEntrypoint": ["python", "/opt/program/train.py"],
        },
        "Environment": {
            "WORKSHOP_DATA_PATH": "/opt/ml/processing/data/complaints.csv",
            "WORKSHOP_MODEL_DIR": "/opt/ml/processing/work",
            "WORKSHOP_ARCHIVE_PATH": "/opt/ml/processing/model/model.tar.gz",
            "WORKSHOP_MODEL_VERSION": version,
            "WORKSHOP_EVALUATE_SEPARATELY": "true",
        },
        "ProcessingInputs": [processing_input("data", dataset_uri)],
        "ProcessingOutputConfig": {"Outputs": [processing_output("model", model_prefix)]},
        "ProcessingResources": {
            "ClusterConfig": {"InstanceCount": 1, "InstanceType": processing_type, "VolumeSizeInGB": 10}
        },
        "NetworkConfig": {"EnableNetworkIsolation": True},
        "StoppingCondition": {"MaxRuntimeInSeconds": 900},
    },
}

evaluation = {
    "Name": "EvaluateModel",
    "Type": "Processing",
    "DependsOn": ["TrainModel"],
    "PropertyFiles": [{
        "PropertyFileName": "EvaluationReport",
        "OutputName": "evaluation",
        "FilePath": "evaluation.json",
    }],
    "Arguments": {
        "RoleArn": job_role,
        "AppSpecification": {
            "ImageUri": training_image,
            "ContainerEntrypoint": ["python", "/opt/program/evaluate.py"],
            "ContainerArguments": [
                "--model", "/opt/ml/processing/model/model.tar.gz",
                "--data", "/opt/ml/processing/data/complaints.csv",
                "--report", "/opt/ml/processing/evaluation/evaluation.json",
            ],
        },
        "ProcessingInputs": [processing_input("model", model_uri), processing_input("data", dataset_uri)],
        "ProcessingResources": {
            "ClusterConfig": {"InstanceCount": 1, "InstanceType": processing_type, "VolumeSizeInGB": 10}
        },
        "ProcessingOutputConfig": {"Outputs": [processing_output("evaluation", report_prefix)]},
        "NetworkConfig": {"EnableNetworkIsolation": True},
        "StoppingCondition": {"MaxRuntimeInSeconds": 900},
    },
}
register = {
    "Name": "RegisterCandidate",
    "Type": "RegisterModel",
    "Arguments": {
        "ModelPackageGroupName": package_group,
        "ModelPackageDescription": f"Workshop pipeline release {version}",
        "ModelApprovalStatus": "PendingManualApproval",
        "SkipModelValidation": "All",
        "CustomerMetadataProperties": {"ReleaseVersion": version},
        "InferenceSpecification": {
            "Containers": [{"Image": serving_image, "ModelDataUrl": model_uri}],
            "SupportedContentTypes": ["application/json"],
            "SupportedResponseMIMETypes": ["application/json"],
            "SupportedRealtimeInferenceInstanceTypes": [serving_type],
        },
        "ModelMetrics": {"ModelQuality": {
            "Statistics": {"ContentType": "application/json", "S3Uri": report_uri},
        }},
    },
}
# Every threshold in config/gate.json must be met before anything is registered.
gate = {
    "Name": "QualityGate",
    "Type": "Condition",
    "Arguments": {
        "Conditions": [{
            "Type": "GreaterThanOrEqualTo",
            "LeftValue": {"Std:JsonGet": {
                "PropertyFile": {"Get": "Steps.EvaluateModel.PropertyFiles.EvaluationReport"},
                "Path": f"multiclass_classification_metrics.{metric}.value",
            }},
            "RightValue": minimum,
        } for metric, minimum in GATE.items()],
        "IfSteps": [register],
        "ElseSteps": [{
            "Name": "RejectBelowThreshold",
            "Type": "Fail",
            "Arguments": {"ErrorMessage": "The model is below the thresholds in config/gate.json."},
        }],
    },
}

print(json.dumps({
    "Version": "2020-12-01",
    "Steps": [training, evaluation, gate],
}, indent=2))
