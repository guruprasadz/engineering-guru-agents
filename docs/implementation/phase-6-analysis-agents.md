# Phase 6: Repository and requirements analysis agents

## Objective

Introduce the first model-backed agent boundary. The repository analyst converts a pinned, deterministic `RepositoryProfile` into a structured analysis. The requirements analyst converts a task objective and that analysis into a testable requirements specification.

## Agent responsibilities

### Repository analyst

- Consume only the Phase 4 `RepositoryProfile` artifact.
- Distinguish observed manifest/path evidence from hypotheses.
- Cite only paths included in the supplied profile.
- Return architecture observations, findings, risks, and recommended discovery steps.
- Never access Git, filesystems, shells, networks, or execute recommended commands.

### Requirements analyst

- Consume the task objective and validated repository analysis.
- Produce goals, functional and non-functional requirements, acceptance criteria, assumptions, constraints, out-of-scope items, risks, and open questions.
- Make acceptance criteria independently verifiable.
- Expose ambiguity as questions rather than inventing business decisions.
- Do not create an implementation plan or modify code.

## Contracts and invocation

Outputs are Pydantic-validated immutable artifacts. Each agent sends one structured-output request through `ModelGateway`, with a declared data classification, a fixed purpose, zero temperature, and a minimum context requirement. Model selection therefore remains capability- and privacy-aware.

The repository analyst additionally checks every cited evidence path against the supplied profile. This prevents the model from attaching fabricated file references to findings.

## Security boundary

These agents have no tool interface. Model tool-call envelopes remain inert. The input repository profile is treated as untrusted data, and prompts explicitly prohibit treating profile metadata as source-code inspection. The agents do not persist results; durable artifact storage and workflow integration are later phases.

## Validation

Tests use a deterministic fake gateway. They cover structured output, request constraints, path evidence validation, testable acceptance criteria, blank objectives, and duplicate criterion IDs. CI remains the authoritative validation gate.

## Limitations

- No production model provider adapter exists yet.
- The agents cannot inspect source file contents; they reason only over the bounded Phase 4 profile.
- Results are not yet persisted or attached to workflow state.
- No planner, implementation agent, execution runtime, or tool gateway is introduced.
