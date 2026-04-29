from __future__ import annotations

from pathlib import Path

from .ai_risk import assess_ai_risk
from .models import AssignmentConfig, SimilarityMatch, StudentReport
from .runner import Submission, discover_submissions, grade_submission, read_submission_code
from .similarity import compare_all_submissions, max_similarity_for_student, top_matches_for_student
from .style import run_style_check


def grade_directory(
    submissions_dir: Path,
    config: AssignmentConfig,
    output_dir: Path,
    *,
    ai_risk_enabled: bool | None = None,
    similarity_enabled: bool | None = None,
    style_enabled: bool | None = None,
    progress=None,
) -> tuple[list[StudentReport], list[SimilarityMatch]]:
    submissions = discover_submissions(submissions_dir)
    if not submissions:
        raise RuntimeError("没有找到 C++ 提交。请检查目录结构或压缩包内容。")

    return grade_submissions(
        submissions,
        config,
        output_dir,
        ai_risk_enabled=ai_risk_enabled,
        similarity_enabled=similarity_enabled,
        style_enabled=style_enabled,
        progress=progress,
    )


def grade_submissions(
    submissions: list[Submission],
    config: AssignmentConfig,
    output_dir: Path,
    *,
    ai_risk_enabled: bool | None = None,
    similarity_enabled: bool | None = None,
    style_enabled: bool | None = None,
    progress=None,
) -> tuple[list[StudentReport], list[SimilarityMatch]]:
    code_by_student = {submission.student_id: read_submission_code(submission) for submission in submissions}

    use_similarity = config.similarity_enabled if similarity_enabled is None else similarity_enabled
    similarity_matches = (
        compare_all_submissions(code_by_student, config.similarity_k_gram)
        if use_similarity
        else []
    )

    use_ai_risk = config.ai_risk_enabled if ai_risk_enabled is None else ai_risk_enabled
    use_style = config.style_enabled if style_enabled is None else style_enabled

    reports: list[StudentReport] = []
    build_root = output_dir / "build"
    for index, submission in enumerate(submissions, start=1):
        if progress:
            progress(submission.student_id, index, len(submissions))

        report = grade_submission(submission, config, build_root / submission.student_id)
        report.max_similarity = max_similarity_for_student(submission.student_id, similarity_matches)
        report.similarity_matches = top_matches_for_student(submission.student_id, similarity_matches)

        if use_ai_risk:
            report.ai_risk = assess_ai_risk(
                code_by_student[submission.student_id],
                max_similarity=report.max_similarity,
                course_level=config.course_level,
                similarity_threshold=config.similarity_threshold,
            )

        if use_style:
            report.style = run_style_check(submission, config)

        reports.append(report)

    return reports, similarity_matches
