# Phase 4: repository intelligence

## Objective

Inspect registered Git repositories and return a deterministic, structured profile without executing repository-controlled code.

## Scope

- Clone public HTTPS repositories from GitHub, GitLab, or Bitbucket into a temporary directory.
- Disable interactive Git prompts, global/system Git configuration, external protocols, Git LFS smudge, and checkout.
- Pin inspection to the resolved commit SHA.
- Read Git tree metadata and selected small manifests directly from Git objects.
- Detect common languages, frameworks, and package managers.
- Recommend likely build, install, and test commands from known manifests.
- Exclude secret-like paths, generated directories, symlinks, submodules, and oversized manifests.
- Expose inspection through `ega project inspect PROJECT_ID`.

## Security boundary

Repository inspection does not check out files to a working tree and does not execute project scripts, package lifecycle hooks, build tools, tests, Git hooks, or Git LFS filters. It reads selected Git blobs by object ID. URLs must use HTTPS on the supported public Git hosts and cannot contain embedded credentials, query strings, or fragments. Git is constrained to HTTPS and runs with isolated configuration and non-interactive settings.

The inspector uses a shallow clone and a time limit. This is a first-stage control, not a complete resource sandbox. A later execution provider must enforce stronger CPU, memory, disk, network, and wall-clock limits. Private repository credentials and arbitrary Git hosts with custom authentication are not supported in this phase.

## Profile contents

The profile includes repository URL, resolved commit SHA, detected languages, frameworks, package managers, root files, a bounded file-path inventory, counts, command recommendations, and warnings. Recommendations are descriptive evidence only; the platform must not execute them automatically.

## Known limitations

- Language and framework detection is manifest- and extension-based, not semantic.
- The first version supports a curated set of common ecosystems.
- File inventory is bounded and secret filtering is conservative but cannot guarantee detection of every sensitive file.
- No profile persistence or incremental refresh is included yet.
- Inspection currently supports public HTTPS repositories on GitHub, GitLab, and Bitbucket.

## Acceptance criteria

- A repository profile is pinned to a 40-character commit SHA.
- Repository-controlled code is not executed during inspection.
- Unsafe URL forms and unsupported hosts are rejected before Git is invoked.
- Sensitive paths, symlinks, submodules, generated directories, and oversized manifests are excluded from content analysis.
- Language/framework detection and command recommendations are deterministic.
- CLI errors are actionable and inspection leaves no persistent checkout behind.
