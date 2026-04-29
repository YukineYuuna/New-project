from __future__ import annotations

import csv
import json
from pathlib import Path

from .models import SimilarityMatch, StudentReport, to_jsonable
from .xlsx import write_grade_workbook


def write_reports(
    output_dir: Path,
    assignment: str,
    reports: list[StudentReport],
    similarity_matches: list[SimilarityMatch],
    similarity_threshold: float,
) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    _write_json(output_dir / "report.json", assignment, reports, similarity_matches)
    _write_summary_csv(output_dir / "summary.csv", reports, similarity_threshold)
    _write_similarity_csv(output_dir / "similarity.csv", similarity_matches)
    _write_markdown(output_dir / "report.md", assignment, reports, similarity_matches, similarity_threshold)
    write_grade_workbook(output_dir / "summary.xlsx", assignment, reports, similarity_matches, similarity_threshold)


def _write_json(
    path: Path,
    assignment: str,
    reports: list[StudentReport],
    similarity_matches: list[SimilarityMatch],
) -> None:
    payload = {
        "assignment": assignment,
        "students": reports,
        "similarity_matches": similarity_matches,
    }
    path.write_text(
        json.dumps(to_jsonable(payload), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _write_summary_csv(
    path: Path,
    reports: list[StudentReport],
    similarity_threshold: float,
) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=[
                "学生",
                "分数",
                "满分",
                "百分比",
                "编译",
                "通过测试数",
                "未通过测试数",
                "最高相似度",
                "AI风险分",
                "AI风险等级",
                "风格工具",
                "风格问题数",
                "复核",
                "错误",
            ],
        )
        writer.writeheader()
        for report in reports:
            passed_tests = sum(1 for test in report.tests if test.status == "passed")
            failed_tests = len(report.tests) - passed_tests
            ai_score = report.ai_risk.score if report.ai_risk else 0
            ai_level = _risk_level_cn(report.ai_risk.level) if report.ai_risk else ""
            style_tool = _style_tool_text(report)
            style_count = report.style.issue_count if report.style and report.style.available else ""
            review = ai_score >= 60 or report.max_similarity >= similarity_threshold
            writer.writerow(
                {
                    "学生": report.student_id,
                    "分数": _num(report.score),
                    "满分": _num(report.max_score),
                    "百分比": _num((report.score / report.max_score * 100) if report.max_score else 0),
                    "编译": "成功" if report.compile_success else "失败",
                    "通过测试数": passed_tests,
                    "未通过测试数": failed_tests,
                    "最高相似度": f"{report.max_similarity:.4f}",
                    "AI风险分": ai_score,
                    "AI风险等级": ai_level,
                    "风格工具": style_tool,
                    "风格问题数": style_count,
                    "复核": "需要复核" if review else "",
                    "错误": report.error,
                }
            )


def _write_similarity_csv(path: Path, matches: list[SimilarityMatch]) -> None:
    with path.open("w", encoding="utf-8-sig", newline="") as file:
        writer = csv.DictWriter(
            file,
            fieldnames=["学生A", "学生B", "相似度", "共享指纹数"],
        )
        writer.writeheader()
        for match in matches:
            writer.writerow(
                {
                    "学生A": match.student_a,
                    "学生B": match.student_b,
                    "相似度": f"{match.score:.4f}",
                    "共享指纹数": match.shared_fingerprints,
                }
            )


def _write_markdown(
    path: Path,
    assignment: str,
    reports: list[StudentReport],
    matches: list[SimilarityMatch],
    similarity_threshold: float,
) -> None:
    lines = [
        f"# {assignment} 批改报告",
        "",
        "## 成绩汇总",
        "",
        "| 学号/姓名 | 分数 | 编译 | 最高相似度 | AI 风险 | 风格问题 | 复核 |",
        "| --- | ---: | --- | ---: | --- | ---: | --- |",
    ]

    for report in sorted(reports, key=lambda item: item.student_id.lower()):
        ai = report.ai_risk
        review = "是" if (ai and ai.score >= 60) or report.max_similarity >= similarity_threshold else ""
        compile_text = "通过" if report.compile_success else "失败"
        ai_text = f"{ai.score} / {_risk_level_cn(ai.level)}" if ai else ""
        style_count = report.style.issue_count if report.style and report.style.available else "跳过"
        lines.append(
            f"| {report.student_id} | {_num(report.score)}/{_num(report.max_score)} | "
            f"{compile_text} | {report.max_similarity:.1%} | {ai_text} | {style_count} | {review} |"
        )

    lines.extend(["", "## 高相似度组合", ""])
    high_matches = [match for match in matches if match.score >= similarity_threshold]
    if high_matches:
        for match in high_matches[:20]:
            lines.append(f"- {match.student_a} 和 {match.student_b}: {match.score:.1%}")
    else:
        lines.append("- 未发现超过阈值的组合。")

    lines.extend(["", "## AI 风险提示", ""])
    for report in sorted(reports, key=lambda item: item.student_id.lower()):
        if not report.ai_risk:
            continue
        lines.append(f"### {report.student_id}")
        lines.append(f"- 风险分：{report.ai_risk.score} ({_risk_level_cn(report.ai_risk.level)})")
        for flag in report.ai_risk.flags:
            lines.append(f"- {flag}")
        lines.append("")

    lines.extend(["", "## 风格检查", ""])
    for report in sorted(reports, key=lambda item: item.student_id.lower()):
        if not report.style:
            continue
        lines.append(f"### {report.student_id}")
        lines.append(f"- 工具：{report.style.tool}")
        lines.append(f"- 结果：{report.style.summary}")
        for issue in report.style.issues[:10]:
            location = f"{issue.path}:{issue.line}" if issue.line else issue.path
            lines.append(f"- {location}：{issue.message}")
        lines.append("")

    path.write_text("\n".join(lines), encoding="utf-8")


def _num(value: float) -> str:
    if float(value).is_integer():
        return str(int(value))
    return f"{value:.2f}"


def _risk_level_cn(level: str) -> str:
    return {"low": "低", "medium": "中", "high": "高"}.get(level, level)


def _style_tool_text(report: StudentReport) -> str:
    if not report.style:
        return ""
    return report.style.tool if report.style.available else "跳过"
