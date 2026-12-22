# OpenAI first-run guide

This guide gets the generic worker through repository analysis, implementation proposal,
isolated application, Docker verification, and independent model review. Pull-request
delivery is deliberately a separate step and is not needed to see the agents work.

## 1. Install and verify the local prerequisites

Use Python 3.11 or newer and Docker Engine/Desktop. From the repository root:

```bash
python -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
pytest
ruff check .
```

The Docker daemon must be running. The worker executes verification only inside the
configured container. It does not execute repository scripts on the host.

## 2. Configure the OpenAI model

Create a local environment file or export these values in the same shell that starts
the worker. Do not commit the file or paste your API key into source control.

```bash
export OPENAI_API_KEY="YOUR_OPENAI_API_KEY"
export OPENAI_BASE_URL="https://api.openai.com/v1"
export EGA_OPENAI_MODEL="gpt-4.1-mini"
export EGA_MODEL_VERSION="gpt-4.1-mini"
export EGA_MODEL_BENCHMARK_ID="manual-smoke-test-unrated"
export EGA_MODEL_QUALITY_SCORE="0.5"
export EGA_MODEL_CONTEXT_WINDOW="32768"
export EGA_MODEL_STRUCTURED_OUTPUT="true"
export EGA_MODEL_TOOL_CALLING="false"
export EGA_MODEL_SYSTEM_MESSAGES="true"
export EGA_MODEL_ACCEPTED_CLASSIFICATIONS="internal"
export EGA_MODEL_INPUT_COST_PER_MILLION="YOUR_CURRENT_INPUT_PRICE"
export EGA_MODEL_OUTPUT_COST_PER_MILLION="YOUR_CURRENT_OUTPUT_PRICE"
export EGA_MODEL_TYPICAL_LATENCY_MS="30000"
export EGA_REPOSITORY_DATA_CLASSIFICATION="internal"
```

The model identifier must be enabled for your OpenAI project and support the Chat
Completions API and JSON-object response mode. The example uses a conservative
32k context budget; confirm the selected model's current limits. Replace both price
placeholders with the current USD-per-million-token prices for your model. These
prices feed admission checks and cost estimates.

The quality score of 0.5 and benchmark label above are explicitly provisional
bootstrap values for a one-model smoke test. They are not a measured evaluation.
Do not use them to compare models or represent production quality. Run the evaluation
suite and replace them before using model ranking for production decisions.

The worker sends repository source context to the configured model. Only use
repositories and data classifications that your organization's OpenAI account and
data-governance policy permit.

## 3. Configure isolated verification

The execution image must be prebuilt, available locally, and pinned by digest.
It must contain the language runtimes, dependencies, and tools needed by the
allowlisted commands for the repository you plan to test.

```bash
export EGA_EXECUTION_IMAGE="registry.example/ega-python@sha256:REPLACE_WITH_64_HEX_DIGEST"
export EGA_VERIFICATION_COMMANDS='[["python","-m","pytest"],["ruff","check","."]]'
ega diagnostics --require-docker
```

Do not copy the example image reference literally. Build and review an execution
image appropriate for your target repository, push it to a registry if needed,
resolve its immutable digest, and make sure that exact image is present locally.
The verification command allowlist is operator-controlled; the model cannot add
commands to it. The container has no network access, so dependencies must already
be installed in the image or available in the mounted workspace.

For a repository that does not use Python, replace the command allowlist and
execution image with its actual build/test toolchain. A failing or unavailable
verification command blocks the pipeline.

## 4. Register a repository and create a task

For a first smoke test, use a disposable public GitHub repository that you control.
Public repositories do not require a read token:

```bash
ega project create --name agent-smoke-test \
  --repository https://github.com/YOUR_ACCOUNT/YOUR_TEST_REPOSITORY
```

Copy the returned project ID, then create a small, bounded task:

```bash
ega task create --project-id PROJECT_ID \
  --objective "Add a small, well-tested feature: describe the exact expected behavior"
```

Copy the returned task ID. The task is intentionally not moved to READY automatically.
The intake states remain explicit so that discovery, specification, and planning are
not silently bypassed. Advance it using the state version returned by each command:

```bash
ega task transition TASK_ID --from-state RECEIVED --to DISCOVERY \
  --expected-version 0 --reason "Begin repository discovery"
ega task transition TASK_ID --from-state DISCOVERY --to SPECIFICATION \
  --expected-version 1 --reason "Discovery reviewed"
ega task transition TASK_ID --from-state SPECIFICATION --to PLANNING \
  --expected-version 2 --reason "Requirements reviewed"
ega task transition TASK_ID --from-state PLANNING --to READY \
  --expected-version 3 --reason "Plan reviewed and ready for implementation"
```

If a command reports a version other than the expected value, stop and inspect
`ega task show TASK_ID`. Do not guess or force a transition.

## 5. Start the worker

In the same shell where the environment variables are configured:

```bash
ega worker --once
```

Use `ega worker` instead if you want the worker to keep polling. The worker should
claim the READY task and execute the pipeline. Inspect progress with:

```bash
ega task show TASK_ID
```

The pipeline records implementation, verification, and review stage results in
the durable journal. A task normally remains in REVIEWING after successful review
until delivery is separately approved. This is expected: it is the point at which
you can inspect the proposed workspace changes without enabling GitHub push/PR
delivery.

The workspace and checkpoint data are stored under `~/.engineering-guru/` by
default. The default repository cache, workspaces, checkpoints, artifacts, and
SQLite database persist across worker restarts.

## 6. Optional: enable GitHub delivery later

A GitHub write credential is not needed to run the agents through review. Only
when you want to push a branch and open a pull request should you configure
`GITHUB_TOKEN` with the minimum repository permissions required for branch
creation and pull-request creation. Private source repositories additionally
need `EGA_GITHUB_READ_TOKEN` with read access.

The task-bound delivery approval still requires the configured GitHub OAuth App
and an authenticated, allowlisted operator:

```bash
export GITHUB_TOKEN="YOUR_GITHUB_DELIVERY_TOKEN"
export EGA_GITHUB_OAUTH_CLIENT_ID="..."
export EGA_GITHUB_OAUTH_CLIENT_SECRET="..."
export EGA_GITHUB_ALLOWED_OPERATORS="your-github-login"
ega auth login
ega policy approval-request --task-id TASK_ID --reason "Authorize reviewed PR delivery"
```

A different allowlisted operator must approve the request. The runtime creates a
pull request only after rechecking the approval. It does not automatically merge.

## Troubleshooting

- **Missing model configuration:** check every required `EGA_MODEL_*` variable and
  `OPENAI_API_KEY`. The bootstrap intentionally refuses to infer model metadata.
- **401/403 from OpenAI:** verify the key, project access, billing, and model access.
- **No eligible model:** the model must satisfy the internal data-classification,
  structured-output, and minimum-context requirements.
- **Docker diagnostics fail:** start Docker and confirm the exact digest-pinned image
  is present locally and usable by your account.
- **Verification fails:** inspect the recorded command exit codes and output. Fix the
  execution image or operator allowlist; do not let the model invent host commands.
- **Task stays REVIEWING:** check the durable stage results. Without a separate
  delivery approval, REVIEWING is the expected safe terminal point for this smoke test.
