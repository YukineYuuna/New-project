from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class TestCase:
    name: str
    input_text: str
    expected_text: str
    points: float
    compare: str = "trim"
    time_limit_seconds: float | None = None
    tolerance: float = 1e-6


@dataclass(frozen=True)
class AssignmentConfig:
    assignment: str
    compiler: str
    compile_args: list[str]
    tests: list[TestCase]
    time_limit_seconds: float
    compile_timeout_seconds: float
    similarity_enabled: bool
    similarity_k_gram: int
    similarity_threshold: float
    ai_risk_enabled: bool
    course_level: str
    style_enabled: bool = True
    style_tool: str = "auto"
    style_timeout_seconds: float = 10.0

    @property
    def max_score(self) -> float:
        return sum(test.points for test in self.tests)


@dataclass(frozen=True)
class Submission:
    student_id: str
    root: Path
    source_files: list[Path]


@dataclass
class TestResult:
    name: str
    status: str
    score: float
    max_score: float
    elapsed_seconds: float
    stdout: str = ""
    stderr: str = ""
    message: str = ""


@dataclass
class SimilarityMatch:
    student_a: str
    student_b: str
    score: float
    shared_fingerprints: int


@dataclass
class AiRiskReport:
    score: int
    level: str
    flags: list[str] = field(default_factory=list)


@dataclass
class StyleIssue:
    path: str
    line: int | None
    message: str
    tool: str


@dataclass
class StyleReport:
    enabled: bool
    tool: str
    available: bool
    issue_count: int
    summary: str
    issues: list[StyleIssue] = field(default_factory=list)


@dataclass
class StudentReport:
    student_id: str
    source_files: list[str]
    compile_success: bool
    compile_command: list[str]
    compile_stdout: str
    compile_stderr: str
    tests: list[TestResult]
    score: float
    max_score: float
    max_similarity: float = 0.0
    similarity_matches: list[SimilarityMatch] = field(default_factory=list)
    ai_risk: AiRiskReport | None = None
    style: StyleReport | None = None
    error: str = ""


def to_jsonable(value: Any) -> Any:
    if isinstance(value, Path):
        return str(value)
    if hasattr(value, "__dataclass_fields__"):
        return {
            key: to_jsonable(getattr(value, key))
            for key in value.__dataclass_fields__
        }
    if isinstance(value, list):
        return [to_jsonable(item) for item in value]
    if isinstance(value, tuple):
        return [to_jsonable(item) for item in value]
    if isinstance(value, dict):
        return {str(key): to_jsonable(item) for key, item in value.items()}
    return value
