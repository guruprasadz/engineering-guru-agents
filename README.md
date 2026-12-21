# Engineering Guru Agents

A model-agnostic, autonomous software engineering platform that can understand repositories, plan engineering work, implement changes, verify them independently, and deliver them through controlled Git workflows.

The platform is intended to support tasks ranging from bounded bug fixes to multi-phase feature and project development. It will begin as a CLI-first application and use the same application services for a future web interface.

## Product direction

The platform combines a persistent engineering workflow, specialized engineering agents, model routing, repository intelligence, and isolated execution environments. It is designed to work with multiple model providers and both local and cloud execution environments.

Autonomy is a product goal, but not an unrestricted permission model. Actions are governed by explicit policies. High-impact operations, such as production deployment, sensitive security changes, and repository protection changes, require human authorization.

## Initial engineering principles

- **Repository-first:** inspect and respect the target repository's architecture, conventions, tests, and documented decisions before changing code.
- **Plan before execution:** express objectives as acceptance criteria and a traceable implementation plan.
- **Independent verification:** implementation and verification are separate responsibilities. An agent must not be the sole authority validating its own changes.
- **Durable state:** persist workflow state and evidence outside execution containers so work can recover from interruptions.
- **Least privilege:** grant only the permissions required for the current task, and apply policy checks to consequential actions.
- **Isolated execution:** run repository code in constrained environments. Docker is the initial isolation mechanism, not a claim that arbitrary untrusted code is perfectly contained.
- **Model agnosticism:** agents request capabilities; a model router selects providers using capability, quality, latency, cost, and availability data.
- **Auditable delivery:** preserve plans, diffs, test evidence, review findings, approvals, and delivery outcomes.
- **Incremental evolution:** prefer a working, testable modular system over premature microservices or dynamically assembled agent teams.

## Development approach

Development proceeds through small, independently reviewable phases. Each phase should define its scope, decisions, acceptance criteria, and validation before implementation begins.

The first phase establishes the product definition and engineering principles. Subsequent phases will define the system architecture, control plane, agent contracts, model routing, execution runtime, security model, and persistent memory. Implementation follows once the essential design boundaries are understood.

## Documentation

- [Product vision](docs/vision/product-vision.md)
- [Engineering principles](docs/vision/engineering-principles.md)

## Status

This repository is in the design and foundation stage. The documents describe intended direction, not a claim that the capabilities are already implemented.
