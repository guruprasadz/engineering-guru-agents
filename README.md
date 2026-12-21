# Engineering Guru Agents

A model-agnostic, autonomous software engineering platform that understands repositories, plans engineering work, implements changes, verifies them independently, and delivers them through controlled Git workflows.

## Product principles
- Repository-first discovery and planning.
- Independent verification and evidence-based completion.
- Durable workflow state outside execution containers.
- Least privilege and policy-governed autonomy.
- Docker-isolated execution with explicit security limitations.
- Model-provider independence and capability-based routing.
- Auditable delivery and incremental evolution.

## Documentation
- [Product vision](docs/vision/product-vision.md)
- [Engineering principles](docs/vision/engineering-principles.md)
- [System architecture overview](docs/architecture/system-overview.md)
- [Control plane and agent architecture](docs/architecture/control-plane-and-agents.md)
- [Workflow lifecycle and execution runtime](docs/architecture/workflow-and-execution.md)

## Development approach
Development proceeds through small, independently reviewable phases. Each phase defines scope, decisions, acceptance criteria, and validation before implementation. Architecture documents describe proposed design, not implemented runtime capabilities.

## Status
Design and foundation stage.