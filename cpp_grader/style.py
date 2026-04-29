from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from .models import AssignmentConfig, StyleIssue, StyleReport, Submission


def run_style_check(submission: Submission, config: AssignmentConfig) -> StyleReport:
    if not config.style_enabled:
        return StyleReport(
            enabled=False,
            tool="未启用",
            available=False,
            issue_count=0,
            summary="未启用风格检查。",
        )

    tool = pick_style_tool(config.style_tool)
    if not tool:
        return StyleReport(
            enabled=True,
            tool=config.style_tool,
            available=False,
            issue_count=0,
            summary="未找到 clang-tidy 或 cpplint，已跳过风格检查。",
        )

    if tool == "clang-tidy":
        return _run_clang_tidy(submission, config)
    if tool == "cpplint":
        return _run_cpplint(submission, config)

    return StyleReport(
        enabled=True,
        tool=tool,
        available=False,
        issue_count=0,
        summary=f"不支持的风格检查工具：{tool}",
    )


def pick_style_tool(requested: str) -> str | None:
    requested = requested.lower().strip()
    if requested in {"", "auto", "自动"}:
        if shutil.which("clang-tidy"):
            return "clang-tidy"
        if shutil.which("cpplint"):
            return "cpplint"
        return None
    if requested == "clang-tidy":
        return "clang-tidy" if shutil.which("clang-tidy") else None
    if requested == "cpplint":
        return "cpplint" if shutil.which("cpplint") else None
    return requested


def _run_clang_tidy(submission: Submission, config: AssignmentConfig) -> StyleReport:
    issues: list[StyleIssue] = []
    raw_output: list[str] = []
    for source_file in submission.source_files:
        command = [
            "clang-tidy",
            str(source_file),
            "--",
            *[arg for arg in config.compile_args if arg != "-O2"],
        ]
        result = _run_command(command, submission.root, config.style_timeout_seconds)
        raw_output.extend(result.splitlines())
        issues.extend(_parse_clang_tidy_output(result, source_file))

    return StyleReport(
        enabled=True,
        tool="clang-tidy",
        available=True,
        issue_count=len(issues),
        summary=_style_summary("clang-tidy", len(issues), raw_output),
        issues=issues[:50],
    )


def _run_cpplint(submission: Submission, config: AssignmentConfig) -> StyleReport:
    command = ["cpplint", "--quiet", *[str(path) for path in submission.source_files]]
    output = _run_command(command, submission.root, config.style_timeout_seconds)
    issues = _parse_cpplint_output(output)
    return StyleReport(
        enabled=True,
        tool="cpplint",
        available=True,
        issue_count=len(issues),
        summary=_style_summary("cpplint", len(issues), output.splitlines()),
        issues=issues[:50],
    )


def _run_command(command: list[str], cwd: Path, timeout: float) -> str:
    try:
        result = subprocess.run(
            command,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        return "\n".join(part for part in [result.stdout, result.stderr] if part)
    except subprocess.TimeoutExpired as exc:
        output = "\n".join(part for part in [exc.stdout or "", exc.stderr or ""] if part)
        return output + f"\n风格检查超时：超过 {timeout} 秒。"
    except OSError as exc:
        return f"风格检查运行失败：{exc}"


def _parse_clang_tidy_output(output: str, fallback_path: Path) -> list[StyleIssue]:
    issues: list[StyleIssue] = []
    pattern = re.compile(r"^(?P<path>.*?):(?P<line>\d+):(?P<col>\d+):\s*(?P<level>warning|error):\s*(?P<message>.*)$")
    for line in output.splitlines():
        match = pattern.match(line.strip())
        if not match:
            continue
        issues.append(
            StyleIssue(
                path=match.group("path") or str(fallback_path),
                line=int(match.group("line")),
                message=match.group("message"),
                tool="clang-tidy",
            )
        )
    return issues


def _parse_cpplint_output(output: str) -> list[StyleIssue]:
    issues: list[StyleIssue] = []
    pattern = re.compile(r"^(?P<path>.*?):(?P<line>\d+):\s*(?P<message>.*)$")
    for line in output.splitlines():
        match = pattern.match(line.strip())
        if not match:
            continue
        issues.append(
            StyleIssue(
                path=match.group("path"),
                line=int(match.group("line")),
                message=match.group("message"),
                tool="cpplint",
            )
        )
    return issues


def _style_summary(tool: str, issue_count: int, raw_lines: list[str]) -> str:
    if issue_count == 0:
        if any("风格检查超时" in line or "运行失败" in line for line in raw_lines):
            return "风格检查未完整完成，请查看明细。"
        return f"{tool} 未发现明显风格问题。"
    return f"{tool} 发现 {issue_count} 个风格提示。"
