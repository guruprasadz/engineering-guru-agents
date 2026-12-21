# Engineering Principles

These principles guide architecture and implementation decisions across the platform. They are intended to be testable constraints, not aspirational slogans.

## 1. Explicit contracts between components

Components should exchange typed, versionable artifacts rather than rely on unrestricted conversational handoffs. Examples include repository profiles, requirements, implementation plans, verification plans, execution results, review findings, and delivery reports.

Each artifact should identify its purpose, required fields, provenance, and version.

## 2. Control plane and execution plane are separate

The control plane owns task state, orchestration, policy decisions, model selection, approvals, and audit records.

The execution plane performs repository operations and runs commands in isolated environments. Execution containers must not own the authoritative workflow state.

This separation permits a task to resume after a container exits, an execution host is replaced, or a model provider changes.

## 3. Agents do not own durable state

Agents are workers invoked by the orchestration system. They receive scoped inputs and return structured outputs. The orchestrator validates those outputs, records them, and decides the next transition.

An agent response is not itself proof that a state transition or external side effect succeeded.

## 4. Independent validation

Implementation and verification must be separate responsibilities. Verification should be based on acceptance criteria and repository evidence, not only on an implementation agent's summary.

Where appropriate, use deterministic tools such as compilers, test runners, linters, type checkers, static analyzers, and reproducible build commands. A review agent can add reasoning-based analysis, but should not replace executable checks.

## 5. Durable, recoverable workflows

Persist the task definition, current state, plan, work item dependencies, agent assignments, execution identifiers, Git references, test results, review findings, approvals, and delivery outcomes.

Workflow transitions should be explicit and validated. Retries must distinguish transient infrastructure failures from deterministic engineering failures. Repeated execution must not silently duplicate external side effects.

## 6. Least privilege and policy enforcement

All consequential actions should pass through a central policy decision point. Tools should receive scoped capabilities rather than broad credentials.

The system should record the requested action, the applicable policy, the authorization result, and the resulting evidence. Human approval must be explicit and attributable.

## 7. Isolated execution by default

Repository code and build scripts execute in constrained environments. The initial runtime may use Docker with non-root users, resource and time limits, restricted writable paths, controlled network access, scoped credentials, and cleanup.

Do not run arbitrary repository commands directly on the host. Do not mount the host Docker socket into task containers. Docker is useful isolation, but it is not a complete security boundary for every threat model. Hardened runtimes or microVMs may be required for more hostile workloads.

## 8. Model-provider independence

Engineering agents request capabilities such as code generation, repository analysis, long-context reasoning, structured output, or tool use. They do not hardcode a provider-specific model name.

The model router uses a maintained catalog and evaluation evidence to select an appropriate model based on capability, quality, context requirements, latency, cost, availability, and task constraints. Provider and model versions, configuration, and relevant execution metadata should be recorded for reproducibility.

## 9. Repository is the source of truth

Repository contents, build configuration, tests, architecture decision records, and explicit project instructions take precedence over inferred memory.

Repository memory can accelerate discovery, but should distinguish verified facts from inferences and should be refreshed when the source repository changes.

## 10. Observable and auditable operation

Each task should produce structured events and artifacts. At minimum, record state transitions, tool invocations, command outputs, model calls, policy decisions, approval events, test results, review findings, Git operations, and delivery outcomes.

Sensitive values must be redacted. Logs should make it possible to reconstruct what happened without exposing credentials or private data.

## 11. Bounded retries and failure handling

Retries should be limited, classified, and observable. Retry transient network or provider failures with backoff where safe. Do not blindly repeat non-idempotent actions such as publishing a release or merging a pull request.

When an engineering attempt fails repeatedly, preserve evidence and transition to a blocked or failed state rather than looping indefinitely.

## 12. Modular monolith before distributed services

Start with a modular application whose internal boundaries are explicit. Keep interfaces clean enough to extract services later, but do not introduce network boundaries, queues, or distributed infrastructure without a demonstrated need.

The same principle applies to agents: start with a central orchestrator and a small set of specialist roles. Add hierarchical supervisors or parallel task execution only when complexity and evaluation results justify them.

## 13. Testability and evaluation from the beginning

Core components should have unit tests and contract tests. Workflows should have integration tests with deterministic fake model and execution providers. Maintain a benchmark set of engineering tasks across representative languages and repository types.

Measure correctness and operational efficiency together. A fast or inexpensive task is not successful if it produces an unsafe or incorrect change.

## 14. Small, reviewable changes

Develop in phases and keep pull requests focused. Each phase should state its goal, non-goals, design decisions, acceptance criteria, validation evidence, and known limitations. Avoid combining foundational architecture decisions with unrelated implementation.
