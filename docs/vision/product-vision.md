# Product Vision

## 1. Vision

Build a general-purpose autonomous software engineering platform that accepts an engineering objective, understands the target repository, creates a plan, executes the work in an isolated environment, independently validates the result, and delivers the change through a controlled engineering workflow.

The platform should behave as a disciplined engineering system rather than a code-generation wrapper. It must preserve project context, provide evidence for its decisions, recover from interruptions, and respect repository and organization policies.

## 2. The problem

Software engineering work requires more than producing source code. An effective change depends on understanding existing architecture, identifying constraints, planning a safe modification, navigating build and test workflows, debugging failures, reviewing the resulting diff, and delivering the change in a form maintainers can evaluate.

A model may generate a plausible patch while missing an invariant, breaking an integration, ignoring project conventions, or incorrectly claiming that a change is complete. A dependable engineering platform must coordinate these activities and make their outcomes observable.

## 3. Product outcomes

The platform is intended to:

1. Understand unfamiliar repositories and identify their languages, modules, build systems, tests, conventions, and documented architectural constraints.
2. Translate natural-language objectives into explicit requirements, acceptance criteria, and ordered work plans.
3. Implement bounded changes while preserving repository conventions and design constraints.
4. Run relevant tests and engineering checks in an isolated execution environment.
5. Review changes independently and report findings with concrete evidence.
6. Create branches and pull requests, monitor CI, and deliver a traceable summary.
7. Resume interrupted work using durable workflow state.
8. Support different model providers and local or cloud execution without coupling product logic to a specific vendor.

## 4. Scope of engineering work

The platform should ultimately support three levels of work.

### 4.1 Task execution

A bounded unit of engineering work with clear expected outcomes. Examples include fixing a defect, adding a validation rule, repairing a CI failure, improving test coverage, or upgrading a dependency.

### 4.2 Feature development

A multi-component change that requires decomposition, design decisions, implementation across modules, and integration testing. Examples include adding pagination to an API or introducing a new authentication flow.

### 4.3 Project development

A multi-phase engineering objective that spans milestones, dependencies, design decisions, and multiple deliverables. The platform should track progress without losing the relationship between the overall objective and individual tasks.

Potential task categories include feature development, bug fixing, refactoring, dependency upgrades, test development, CI repair, pull-request review, performance investigation, and architecture evolution.

## 5. Product principles

- **Engineering correctness over code volume.** A smaller verified change is preferable to a larger unverified patch.
- **Evidence over assertion.** Completion claims must be supported by test results, review evidence, and explicit acceptance checks.
- **Separation of responsibilities.** Planning, implementation, verification, review, and delivery should have distinct responsibilities and structured outputs.
- **Persistent workflow.** Durable task state must not live only in an agent conversation or an ephemeral container.
- **Policy-governed autonomy.** The platform should automate routine work while restricting high-impact actions through explicit authorization.
- **Replaceable infrastructure.** Model providers, execution backends, Git hosting integrations, and user interfaces should be replaceable behind stable interfaces.
- **Progressive complexity.** Start with a central orchestrator and well-defined specialist roles. Introduce hierarchical supervision or parallel execution only when measured needs justify them.

## 6. Autonomy and trust

Autonomy means the platform can carry a task through planning, implementation, verification, review, and pull-request creation without continuous human direction. It does not mean every action is automatically authorized.

The policy layer must distinguish low-risk actions from operations with broad or irreversible impact. Reading a repository, editing an isolated worktree, and running approved tests can generally be permitted within task scope. Production deployment, changes to repository protection, access-control changes, and sensitive security operations require explicit authorization.

Automatic merging may be supported only when repository policy permits it and required evidence is present. At minimum, the platform should verify that the change is in scope, required CI checks pass, acceptance criteria are satisfied, and no blocking review findings remain.

## 7. User experience

The initial interface is a command-line application. CLI commands should invoke application services rather than contain workflow logic themselves. A future web interface must use those same services.

Users should be able to register projects, submit objectives, inspect plans, follow execution, review evidence, provide approvals, and retrieve delivery results.

## 8. Initial validation strategy

The platform will be validated against real repositories, beginning with bounded tasks in a separate portfolio-simulator project. That repository is a customer-like integration target and benchmark; it is not the home of this platform's implementation.

Evaluation should measure task completion, acceptance-criteria pass rate, escaped defects, human intervention, completion time, cost per successful task, and recovery from interrupted execution.

## 9. Non-goals for the initial foundation

The initial foundation does not attempt to deliver:
- Unrestricted autonomous production deployment.
- A fully dynamic, self-organizing agent society.
- A mandatory microservices architecture.
- A Kubernetes-based execution platform before scale requires it.
- A web interface before the CLI and application-service boundaries are stable.
- A single-provider model implementation.

These may be revisited through explicit decisions as evidence and requirements emerge.

## 10. Definition of product success

The platform is successful when it can take a clearly scoped task in a repository it has not previously modified, produce a traceable plan, implement the change in an isolated environment, run appropriate checks, identify remaining risks honestly, and create a reviewable pull request with enough evidence for a human maintainer to make a confident decision.
