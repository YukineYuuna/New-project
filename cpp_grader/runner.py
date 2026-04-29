from __future__ import annotations

import os
import subprocess
import time
from pathlib import Path

from .compare import compare_output
from .models import AssignmentConfig, StudentReport, Submission, TestResult


CPP_SUFFIXES = {".cpp", ".cc", ".cxx", ".c++"}


def discover_submissions(submissions_dir: Path) -> list[Submission]:
    submissions_dir = submissions_dir.resolve()
    if not submissions_dir.exists():
        raise FileNotFoundError(f"Submissions directory does not exist: {submissions_dir}")

    submissions: list[Submission] = []

    for child in sorted(submissions_dir.iterdir(), key=lambda item: item.name.lower()):
        if child.is_dir():
            sources = _source_files(child)
            if sources:
                submissions.append(Submission(child.name, child, sources))
        elif child.is_file() and child.suffix.lower() in CPP_SUFFIXES:
            submissions.append(Submission(child.stem, child.parent, [child.resolve()]))

    return submissions


def grade_submission(
    submission: Submission,
    config: AssignmentConfig,
    build_dir: Path,
) -> StudentReport:
    build_dir.mkdir(parents=True, exist_ok=True)
    executable = build_dir / _exe_name(submission.student_id)
    compile_command = [
        config.compiler,
        *config.compile_args,
        *[str(path) for path in submission.source_files],
        "-o",
        str(executable),
    ]

    try:
        compile_result = subprocess.run(
            compile_command,
            cwd=str(submission.root),
            capture_output=True,
            text=True,
            timeout=config.compile_timeout_seconds,
        )
    except FileNotFoundError as exc:
        return StudentReport(
            student_id=submission.student_id,
            source_files=[str(path) for path in submission.source_files],
            compile_success=False,
            compile_command=compile_command,
            compile_stdout="",
            compile_stderr=str(exc),
            tests=[],
            score=0.0,
            max_score=config.max_score,
            error=f"Compiler not found: {config.compiler}",
        )
    except subprocess.TimeoutExpired as exc:
        return StudentReport(
            student_id=submission.student_id,
            source_files=[str(path) for path in submission.source_files],
            compile_success=False,
            compile_command=compile_command,
            compile_stdout=exc.stdout or "",
            compile_stderr=exc.stderr or "",
            tests=[],
            score=0.0,
            max_score=config.max_score,
            error="Compilation timed out.",
        )

    if compile_result.returncode != 0:
        return StudentReport(
            student_id=submission.student_id,
            source_files=[str(path) for path in submission.source_files],
            compile_success=False,
            compile_command=compile_command,
            compile_stdout=compile_result.stdout,
            compile_stderr=compile_result.stderr,
            tests=[],
            score=0.0,
            max_score=config.max_score,
            error="Compilation failed.",
        )

    test_results = [
        _run_test(executable, test, config.time_limit_seconds, submission.root)
        for test in config.tests
    ]
    score = sum(result.score for result in test_results)

    return StudentReport(
        student_id=submission.student_id,
        source_files=[str(path) for path in submission.source_files],
        compile_success=True,
        compile_command=compile_command,
        compile_stdout=compile_result.stdout,
        compile_stderr=compile_result.stderr,
        tests=test_results,
        score=score,
        max_score=config.max_score,
    )


def read_submission_code(submission: Submission) -> str:
    chunks: list[str] = []
    for source_file in submission.source_files:
        try:
            chunks.append(source_file.read_text(encoding="utf-8", errors="ignore"))
        except OSError:
            continue
    return "\n".join(chunks)


def _source_files(root: Path) -> list[Path]:
    return sorted(
        (path.resolve() for path in root.rglob("*") if path.is_file() and path.suffix.lower() in CPP_SUFFIXES),
        key=lambda item: str(item).lower(),
    )


def _run_test(executable: Path, test, default_timeout: float, cwd: Path) -> TestResult:
    timeout = test.time_limit_seconds or default_timeout
    started = time.perf_counter()
    try:
        result = subprocess.run(
            [str(executable)],
            input=test.input_text,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=str(cwd),
        )
    except subprocess.TimeoutExpired as exc:
        elapsed = time.perf_counter() - started
        return TestResult(
            name=test.name,
            status="timeout",
            score=0.0,
            max_score=test.points,
            elapsed_seconds=elapsed,
            stdout=exc.stdout or "",
            stderr=exc.stderr or "",
            message=f"Exceeded {timeout} seconds.",
        )

    elapsed = time.perf_counter() - started

    if result.returncode != 0:
        return TestResult(
            name=test.name,
            status="runtime_error",
            score=0.0,
            max_score=test.points,
            elapsed_seconds=elapsed,
            stdout=result.stdout,
            stderr=result.stderr,
            message=f"Process exited with code {result.returncode}.",
        )

    passed, message = compare_output(result.stdout, test.expected_text, test.compare, test.tolerance)
    return TestResult(
        name=test.name,
        status="passed" if passed else "failed",
        score=test.points if passed else 0.0,
        max_score=test.points,
        elapsed_seconds=elapsed,
        stdout=result.stdout,
        stderr=result.stderr,
        message="" if passed else message,
    )


def _exe_name(student_id: str) -> str:
    suffix = ".exe" if os.name == "nt" else ""
    safe = "".join(char if char.isalnum() or char in ("-", "_") else "_" for char in student_id)
    return f"{safe}{suffix}"
