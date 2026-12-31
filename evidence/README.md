# Evidence index

Account IDs are hidden.

| ID | Criterion | Marks | Evidence |
|---|---|---:|---|
| A1 | Automated cloud ML pipeline | 10 | [Both runs succeeded](screenshots/01-pipeline-runs.png), [steps of the version 2 run](screenshots/02-pipeline-run-result.png) |
| A2 | Evaluation-based registration gate and failure test | 10 | [Gate passed on AWS](screenshots/03-quality-gate-passed.png), [evaluation scores from AWS](screenshots/05-evaluation-scores.png). Local failure test: [scores](screenshots/07-failed-model-test-scores.png), [rejected](screenshots/08-failed-model-test-rejected.png), [all gate tests](screenshots/09-gate-tests-passed.png) |
| A3 | Model registry, versioning and approval | 10 | [Two versions pending](screenshots/04-versions-pending.png), [version 1 approved](screenshots/06-version1-approved.png), [both versions approved](screenshots/11-both-versions-approved.png) |
| A4 | Separate CI/CD deployment workflow | 10 | [Unapproved version blocked](screenshots/10-unapproved-deployment-blocked.png), [approved version deployed, in service and returning `v2`](screenshots/12-deployment-succeeded.png) |
| A5 | Authenticated inference and deployed model verification | 7 | [Signed call returns `v2`, unsigned call gets HTTP 403](screenshots/13-authenticated-inference.png) |
| A6 | Rollback strategy and verification | 3 | Section 5 of the technical decision note (submitted separately) |
| B1 | Managed FM integration and use case relevance | 10 | [Validated draft reply from Nova Lite (fabricated ticket)](screenshots/14-masking-and-draft-reply.png) |
| B2 | Output validation | 8 | [Valid output accepted](screenshots/14-masking-and-draft-reply.png). Invalid output rejected in `test_invalid_output_*`: [test list](screenshots/17-app-tests.png), [33 passed](screenshots/18-app-tests-result.png) |
| B3 | Sensitive data protection and PII handling | 8 | [Original and masked message](screenshots/14-masking-and-draft-reply.png). `test_no_original_pii_is_sent_to_any_service` and `test_masking`: [test list](screenshots/17-app-tests.png), [33 passed](screenshots/18-app-tests-result.png) |
| B4 | Output safety and guardrails | 8 | [Unsafe draft blocked by the real guardrail](screenshots/15-unsafe-draft-blocked.png) (a fixed test text, not model output). Withheld if the guardrail fails: [test list](screenshots/17-app-tests.png), [33 passed](screenshots/18-app-tests-result.png) |
| B5 | Safe dependency failure handling | 6 | [Safe fallback when Bedrock is unreachable](screenshots/16-bedrock-outage-fallback.png). Throttling, timeout and classifier failure: [test list](screenshots/17-app-tests.png), [33 passed](screenshots/18-app-tests-result.png) |
| C1 | Architecture diagram | 3 | [Architecture](../docs/architecture.md) |
| C2 | Repository, configuration and execution instructions | 3 | [README](../README.md) |
| C3 | Demonstration and supporting evidence | 4 | Demo video (submitted separately) and the screenshots in this index |
