# Architecture

```mermaid
flowchart TB
    subgraph P["1. ML pipeline: SageMaker Pipelines"]
        D[("S3 data")] --> T["Train<br/>(Processing job)"] --> E["Evaluate<br/>(Processing job)"] --> G{"Quality gate<br/>config/gate.json"}
        G -- Fail --> X["Stop. Nothing registered"]
        G -- Pass --> R["Model Registry<br/>Pending approval"]
    end
    R --> H["Person approves version"]
    subgraph C["2. Separate CI/CD: GitHub Actions"]
        W["Deploy workflow<br/>(OIDC, no stored keys)"] --> K{"Approved?"}
        K -- No --> S["Stop"]
        K -- Yes --> Y["Deploy and check version"]
    end
    H --> W
    Y --> EP["SageMaker endpoint"]
    subgraph A["3. Ticket assistant: Python"]
        M["Mask PII"] --> Q["Classify"] --> F["Draft reply"] --> V["Validate"] --> Z{"Safe?"}
        Z -- Yes --> O["Draft shown to agent"]
        Z -- "No, or check failed" --> B["Safe fallback<br/>human review"]
        Q -. failure .-> B
        F -. failure .-> B
        V -. invalid .-> B
    end
    Q -- "IAM signed call" --> EP
    F -- "IAM signed call" --> N["Amazon Bedrock<br/>Nova Lite"]
    Z -- "IAM signed call" --> GR["Bedrock Guardrail"]
```

Training runs as a SageMaker **Processing** job because the AWS account has no quota for training jobs.
The script, data and output are the same as they would be in a training job.
