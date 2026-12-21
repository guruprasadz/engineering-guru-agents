# Phase 3.1: persistence migrations and CI

## Objective

Make the Phase 3 persistence layer safe to evolve and ensure every pull request executes the automated test suite.

## Changes

- Add Alembic as the schema migration tool.
- Add an initial migration for projects, tasks, state events, and their indexes.
- Apply migrations automatically when the CLI initializes its database.
- Adopt complete databases created by the original Phase 3 metadata bootstrap by stamping the baseline revision.
- Reject partially initialized legacy schemas rather than guessing how to repair them.
- Add migration tests for fresh databases, existing Phase 3 databases, and incomplete schemas.
- Add GitHub Actions CI for Python 3.11, 3.12, and 3.13.

## Safety and compatibility

The migration bootstrap distinguishes three cases:

1. A fresh database has no application tables and is upgraded to the current Alembic head.
2. A complete pre-migration Phase 3 database has all three application tables and is stamped at the baseline revision without recreating data.
3. A partial application schema fails with an explicit error. It is not modified automatically.

Back up persistent databases before upgrading. Future schema changes must be represented by new, reviewed Alembic revisions. Do not edit an already-applied migration.

## Validation

The CI workflow installs the package and development dependencies, then runs pytest on Python 3.11, 3.12, and 3.13.

The migration tests are included in the suite. This change has not been executed in the authoring environment; the GitHub Actions result is the authoritative execution evidence for this PR.
