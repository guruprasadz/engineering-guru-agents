"""Structured contracts produced by repository inspection."""

from pydantic import BaseModel, ConfigDict, Field


class RecommendedCommand(BaseModel):
    model_config = ConfigDict(frozen=True)

    kind: str = Field(pattern="^(build|test|install|lint)$")
    command: str = Field(min_length=1, max_length=500)
    rationale: str = Field(min_length=1, max_length=500)


class RepositoryProfile(BaseModel):
    model_config = ConfigDict(frozen=True)

    repository_url: str
    commit_sha: str = Field(pattern="^[0-9a-f]{40}$")
    languages: list[str]
    frameworks: list[str]
    package_managers: list[str]
    root_files: list[str]
    file_paths: list[str]
    inspected_file_count: int = Field(ge=0)
    analyzed_file_count: int = Field(ge=0)
    recommended_commands: list[RecommendedCommand]
    warnings: list[str]
