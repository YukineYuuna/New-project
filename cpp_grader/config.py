from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .models import AssignmentConfig, TestCase


DEFAULT_COMPILE_ARGS = ["-std=c++17", "-O2", "-Wall", "-Wextra"]


class ConfigError(ValueError):
    """Raised when an assignment config cannot be loaded."""


def load_assignment_config(path: Path) -> AssignmentConfig:
    path = path.resolve()
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ConfigError(f"Invalid JSON in {path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigError("Config root must be a JSON object.")

    tests = [_load_test_case(item, path.parent) for item in raw.get("tests", [])]
    if not tests:
        raise ConfigError("Config must define at least one test case.")

    similarity = raw.get("similarity", {})
    ai_risk = raw.get("ai_risk", {})
    style = raw.get("style", {})

    return AssignmentConfig(
        assignment=str(raw.get("assignment", path.stem)),
        compiler=str(raw.get("compiler", "g++")),
        compile_args=[str(item) for item in raw.get("compile_args", DEFAULT_COMPILE_ARGS)],
        tests=tests,
        time_limit_seconds=float(raw.get("time_limit_seconds", 2.0)),
        compile_timeout_seconds=float(raw.get("compile_timeout_seconds", 20.0)),
        similarity_enabled=bool(similarity.get("enabled", True)),
        similarity_k_gram=int(similarity.get("k_gram", 8)),
        similarity_threshold=float(similarity.get("threshold", 0.75)),
        ai_risk_enabled=bool(ai_risk.get("enabled", True)),
        course_level=str(raw.get("course_level", ai_risk.get("course_level", "beginner"))),
        style_enabled=bool(style.get("enabled", True)),
        style_tool=str(style.get("tool", "auto")),
        style_timeout_seconds=float(style.get("timeout_seconds", 10.0)),
    )


def _load_test_case(raw: Any, base_dir: Path) -> TestCase:
    if not isinstance(raw, dict):
        raise ConfigError("Each test case must be an object.")

    name = str(raw.get("name", "unnamed"))
    input_text = _read_text_field(raw, "input", "input_file", base_dir)
    expected_text = _read_text_field(raw, "expected", "expected_file", base_dir)

    if "expected" not in raw and "expected_file" not in raw:
        raise ConfigError(f"Test case {name!r} must define expected or expected_file.")

    return TestCase(
        name=name,
        input_text=input_text,
        expected_text=expected_text,
        points=float(raw.get("points", 1.0)),
        compare=str(raw.get("compare", "trim")),
        time_limit_seconds=(
            float(raw["time_limit_seconds"])
            if "time_limit_seconds" in raw
            else None
        ),
        tolerance=float(raw.get("tolerance", 1e-6)),
    )


def _read_text_field(raw: dict[str, Any], inline_key: str, file_key: str, base_dir: Path) -> str:
    if inline_key in raw:
        return str(raw[inline_key])
    if file_key in raw:
        file_path = (base_dir / str(raw[file_key])).resolve()
        return file_path.read_text(encoding="utf-8")
    return ""
