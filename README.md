# Ticket Assistant

Applied AI Deployment Assessment, MSc in Data Science and AI, University of Moratuwa
**Author:** Rashmi Pubuditha

## What this project does

This project helps customer support agents answer tickets faster. For each customer message, it:

1. **Hides personal data**, such as emails, phone numbers and the customer's name.
2. **Predicts the category** (billing, delivery, service or technical) with a custom model on Amazon SageMaker AI.
3. **Writes a summary and a draft reply** with Amazon Nova Lite on Amazon Bedrock.
4. **Checks the draft** for the correct format and for unsafe content.
5. **Shows the draft to the agent**, who reviews it. Nothing is sent to a customer automatically.

If any step fails, no draft is shown and the agent handles the ticket.

## Where to find everything

| Item | Location |
|---|---|
| Architecture diagram | [docs/architecture.md](docs/architecture.md) |
| Evidence for each marking criterion | [evidence/README.md](evidence/README.md) |
| ML pipeline | [pipeline.yaml](pipeline.yaml), [scripts/pipeline-definition.py](scripts/pipeline-definition.py) |
| Rules for accepting a model | [config/gate.json](config/gate.json), [src/gate.py](src/gate.py) |
| CI/CD workflows | [Tests](.github/workflows/ci.yml), [deployment](.github/workflows/deploy-approved.yml) |
| Ticket assistant code | [app/](app) |
| Synthetic test data | [data/complaints.csv](data/complaints.csv) (240 messages, 60 in each category) |
| Tests | [tests/](tests) |
| Technical decision note and demo video | Submitted separately, not stored in this repository |

**The AWS resources were deleted after the evidence was collected**, so the endpoint is no longer running.
The tests below still work without AWS. To run the full project, follow the AWS steps to create the resources again.

## Quick check without AWS

You need Git Bash and [`uv`](https://docs.astral.sh/uv/).

```bash
uv venv --python 3.13 .venv
source .venv/Scripts/activate                            # Linux/macOS: .venv/bin/activate
uv pip install -r requirements.txt -r requirements-app.txt
python -m pytest tests -v
```

You should see **38 passed**.

| File | What it shows |
|---|---|
| `tests/test_gate.py` | A model that fails the evaluation rules is rejected |
| `tests/test_app.py` | Personal data is hidden, bad output is rejected, and failures are handled safely |

## Rules for accepting a model

A model is registered only if it passes both rules in `config/gate.json`.

| Rule | Minimum | Reason | Version 2 result |
|---|---:|---|---:|
| Macro F1 | 0.75 | Treats all four categories equally. Random guessing gives about 0.25 | 0.764 |
| Recall of every category | 0.60 | A good average can hide one weak category | 0.667 (lowest) |

After that, a person must approve the version before it can be deployed.

## Set up for AWS

You also need an AWS account, AWS CLI v2, Docker Desktop and GitHub CLI. These steps create AWS resources that
can cost money. First install the project as shown in the quick check above.
Run everything in Git Bash, in the same terminal.

```bash
cp .venv/Scripts/python.exe .venv/Scripts/python3.exe    # Windows only

aws login --profile ticket                               # region ap-south-1
export AWS_PROFILE=ticket AWS_REGION=ap-south-1 WORKSHOP_STACK=ticket-assistant
export WORKSHOP_ACCOUNT_ID=$(aws sts get-caller-identity --query Account --output text)
# Windows cannot store the long ECR password, so use separate Docker settings (outside the repository)
export DOCKER_CONFIG="$HOME/.docker-ticket"
mkdir -p "$DOCKER_CONFIG"
[ -f "$DOCKER_CONFIG/config.json" ] || echo '{"auths":{"none":{}}}' > "$DOCKER_CONFIG/config.json"
docker buildx create --name ticket-ecr --driver docker-container --use    # once
```

## Run on AWS

**1. Train, evaluate and register.** Use a new version label each time.

```bash
bash scripts/deploy.sh v1
bash scripts/deploy.sh v2
```

**2. Give GitHub Actions access (once).** Add the values it prints as repository variables:
`AWS_DEPLOY_ROLE_ARN`, `AWS_MODEL_EXECUTION_ROLE_ARN`, `AWS_REGION`, `WORKSHOP_ACCOUNT_ID`, `WORKSHOP_STACK`.

```bash
github_subject=$(gh api repos/{owner}/{repo} \
  --jq '"repo:\(.owner.login)@\(.owner.id)/\(.name)@\(.id):ref:refs/heads/main"')
bash scripts/setup-github-iam.sh "$github_subject"
```

**3. Approve and deploy.** Approve a version in SageMaker Studio. Then run the GitHub workflow
**Deploy approved SageMaker release** with its ARN. The workflow stops if the version is not approved.

**4. Call the endpoint.** The first call is signed with your AWS credentials. The second is not, and gets HTTP 403.

```bash
aws sagemaker-runtime invoke-endpoint --endpoint-name ticket-assistant \
  --content-type application/json --body fileb://events/complaint.json result.json && cat result.json

curl -s -w '\nHTTP %{http_code}\n' -X POST \
  https://runtime.sagemaker.ap-south-1.amazonaws.com/endpoints/ticket-assistant/invocations \
  -H 'Content-Type: application/json' --data-binary @events/complaint.json
```

**5. Create the guardrail and run the assistant.**

```bash
aws cloudformation deploy --template-file guardrail.yaml --stack-name ticket-assistant-guardrail
output() { aws cloudformation describe-stacks --stack-name ticket-assistant-guardrail \
  --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue" --output text; }
export BEDROCK_GUARDRAIL_ID=$(output GuardrailId) BEDROCK_GUARDRAIL_VERSION=$(output GuardrailVersion)

ticket="I was charged twice. Email jane@example.com or call 0771234567. Jane"
python -m app.cli --name "Jane Perera" --message "$ticket"                        # normal
python -m app.cli --name "Jane Perera" --message "$ticket" --demo-unsafe-draft    # blocked by the guardrail
BEDROCK_ENDPOINT_URL=https://localhost:9 \
  python -m app.cli --name "Jane Perera" --message "$ticket"                      # outage, safe fallback
```

| Optional setting | Default |
|---|---|
| `BEDROCK_MODEL_ID` | `apac.amazon.nova-lite-v1:0` |
| `WORKSHOP_PROCESSING_INSTANCE_TYPE` | `ml.t3.medium` (training and evaluation) |
| `WORKSHOP_INSTANCE_TYPE` | `ml.t2.medium` (endpoint) |

## Clean up

Run this when you finish. Delete the endpoint first, because it costs the most.
**These commands permanently delete the project's AWS resources and the files in its bucket.**

```bash
remove() { aws cloudformation delete-stack --stack-name "$1" &&
  aws cloudformation wait stack-delete-complete --stack-name "$1"; }
bucket=$(aws cloudformation describe-stacks --stack-name ticket-assistant-assets \
  --query "Stacks[0].Outputs[?OutputKey=='ArtifactBucket'].OutputValue" --output text)
echo "$bucket"                                   # check that this is the project bucket

remove ticket-assistant
aws sagemaker list-endpoints                     # must be empty
for s in guardrail studio pipeline github-iam; do remove "ticket-assistant-$s"; done

for arn in $(aws sagemaker list-model-packages --model-package-group-name ticket-assistant-registry \
    --query 'ModelPackageSummaryList[].ModelPackageArn' --output text); do
  aws sagemaker delete-model-package --model-package-name "$arn"
done
remove ticket-assistant-registry

aws s3 rm "s3://$bucket" --recursive
remove ticket-assistant-assets
```

## Reused code and own contributions

Two MIT-licensed course workshops were the starting point: the
SageMaker AI Signal to Insight to Action Workshop (Ravindu Fernando) and the
[Bedrock workshop](https://github.com/rav94/ai-signal-insight-action-workshop).

| Files | Origin |
|---|---|
| `bootstrap.yaml`, `registry.yaml`, `studio.yaml`, `template.yaml`, `github-deploy-iam.yaml`, `Dockerfile`, `requirements.txt`, `src/dataset.py`, `src/serve.py`, `scripts/deploy-approved.sh`, `scripts/setup-github-iam.sh`, `.github/workflows/deploy-approved.yml` | SageMaker workshop, unchanged |
| `scripts/pipeline-definition.py`, `scripts/deploy.sh`, `pipeline.yaml` | SageMaker workshop, **changed**: training runs as a Processing job, two gate criteria read from `gate.json` |
| `src/train.py`, `src/evaluate.py`, `scripts/smoke-containers.sh`, `.github/workflows/ci.yml` | SageMaker workshop, **changed**: writes the model archive, macro F1 and recall per category, runs the unit tests |
| `data/complaints.csv` | 64 workshop rows, **176 new** synthetic rows |
| `guardrail.yaml`, `app/bedrock_client.py`, JSON parsing in `app/validation.py` | **Adapted** from the Bedrock workshop |
| `config/gate.json`, `src/gate.py`, `app/pii.py`, `app/safety.py`, `app/assistant.py`, `app/cli.py`, `tests/` | **New** |

All customer messages and personal data are fabricated.

## Known limits

- Nova Lite is called through an Asia Pacific inference profile, so Bedrock may process the masked text in another
  Asia Pacific Region, such as Tokyo or Sydney.
- Pattern matching cannot find every name or address. The agent supplies the customer name so that it can be masked.
- Some long numbers, such as dates written as 12-05-2026, are masked as phone numbers. This is the safer mistake.
- The dataset is small and synthetic, so the scores do not predict performance on real tickets.
