# Phase 10: Implementation and Independent Verification Agents

## Goal

Introduce agents that can propose code changes and independently assess evidence without giving either agent direct access to the host, Git, Docker, or durable credentials.

## Delivered in this phase

- `ImplementationAgent` converts an objective, requirements specification, repository analysis, and explicitly supplied repository context into a structured `ImplementationProposal`.
- Proposals contain complete file contents for create/update operations, explicit deletions, rationale, a test plan, and risks.
- Proposal contracts reject duplicate paths, traversal paths, absolute paths, and attempts to modify Git metadata.
- `VerificationAgent` evaluates a proposal against every acceptance criterion and independently collected command results.
- Verification fails closed when criteria are omitted, command results are missing, commands fail, or a model attempts to report success despite failed evidence.
- Both agents use the provider-neutral model gateway and structured Pydantic response validation.

## Capability boundary

These agents do not read or write files, run shell commands, apply patches, create commits, or invoke Docker. The implementation agent emits a proposal only. The verification agent consumes evidence supplied by the control plane and cannot execute the implementation's test plan itself.

This is deliberate. A later orchestration and policy phase will decide whether and how a proposal is applied. A separate execution component will collect command results. The verifier must not be given implementation credentials or mutation capabilities.

## Verification semantics

A passing report requires all acceptance criteria to be explicitly covered, every supplied command to have exit code zero, every criterion to pass, and no unresolved findings. A model-generated report is an assessment, not cryptographic proof that commands ran; command provenance and immutable evidence persistence will be addressed by the workflow journal and execution integration phases.

## Limitations

- Repository context is supplied by the caller; no retrieval/indexing is performed here.
- File proposals are whole-file replacements, not token-level patches.
- Command result provenance is not yet cryptographically attested.
- No proposal application, retries, orchestration, policy enforcement, or PR delivery is included.

## Validation

Run `pytest` and `ruff check .`. GitHub Actions validates Python 3.11, 3.12, and 3.13.
