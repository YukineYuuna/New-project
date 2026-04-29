from __future__ import annotations

import html
import zipfile
from pathlib import Path
from typing import Iterable

from .models import SimilarityMatch, StudentReport


def write_grade_workbook(
    path: Path,
    assignment: str,
    reports: list[StudentReport],
    matches: list[SimilarityMatch],
    similarity_threshold: float,
) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    sheets = [
        ("成绩汇总", _summary_rows(reports, similarity_threshold)),
        ("相似度", _similarity_rows(matches)),
        ("学生明细", _detail_rows(reports)),
    ]
    _write_xlsx(path, sheets)


def _summary_rows(reports: list[StudentReport], similarity_threshold: float) -> list[list[object]]:
    rows: list[list[object]] = [[
        "学生", "分数", "满分", "百分比", "编译", "通过测试数", "未通过测试数",
        "最高相似度", "AI风险分", "AI风险等级", "风格工具", "风格问题数", "复核", "错误",
    ]]
    for report in sorted(reports, key=lambda item: item.student_id.lower()):
        passed = sum(1 for test in report.tests if test.status == "passed")
        failed = len(report.tests) - passed
        ai_score = report.ai_risk.score if report.ai_risk else 0
        ai_level = _risk_level_cn(report.ai_risk.level) if report.ai_risk else ""
        style_tool = _style_tool_text(report)
        style_count = report.style.issue_count if report.style and report.style.available else ""
        review = "需要复核" if ai_score >= 60 or report.max_similarity >= similarity_threshold else ""
        rows.append([
            report.student_id,
            report.score,
            report.max_score,
            (report.score / report.max_score * 100) if report.max_score else 0,
            "成功" if report.compile_success else "失败",
            passed,
            failed,
            f"{report.max_similarity:.1%}",
            ai_score,
            ai_level,
            style_tool,
            style_count,
            review,
            report.error,
        ])
    return rows


def _similarity_rows(matches: list[SimilarityMatch]) -> list[list[object]]:
    rows: list[list[object]] = [["学生A", "学生B", "相似度", "共享指纹数"]]
    for match in matches:
        rows.append([match.student_a, match.student_b, f"{match.score:.1%}", match.shared_fingerprints])
    return rows


def _detail_rows(reports: list[StudentReport]) -> list[list[object]]:
    rows: list[list[object]] = [["学生", "类型", "名称/工具", "结果", "说明"]]
    for report in sorted(reports, key=lambda item: item.student_id.lower()):
        for test in report.tests:
            rows.append([
                report.student_id,
                "测试点",
                test.name,
                _status_cn(test.status),
                test.message,
            ])
        if report.ai_risk:
            rows.append([
                report.student_id,
                "AI风险",
                f"{report.ai_risk.score} / {_risk_level_cn(report.ai_risk.level)}",
                "；".join(report.ai_risk.flags),
                "",
            ])
        if report.style:
            rows.append([
                report.student_id,
                "风格检查",
                report.style.tool,
                report.style.summary,
                "；".join(issue.message for issue in report.style.issues[:5]),
            ])
    return rows


def _write_xlsx(path: Path, sheets: list[tuple[str, list[list[object]]]]) -> None:
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", _content_types(len(sheets)))
        archive.writestr("_rels/.rels", _root_rels())
        archive.writestr("xl/workbook.xml", _workbook_xml([name for name, _rows in sheets]))
        archive.writestr("xl/_rels/workbook.xml.rels", _workbook_rels(len(sheets)))
        archive.writestr("xl/styles.xml", _styles_xml())
        for index, (_name, rows) in enumerate(sheets, start=1):
            archive.writestr(f"xl/worksheets/sheet{index}.xml", _sheet_xml(rows))


def _content_types(sheet_count: int) -> str:
    sheet_overrides = "\n".join(
        f'<Override PartName="/xl/worksheets/sheet{index}.xml" '
        f'ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>'
        for index in range(1, sheet_count + 1)
    )
    return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
{sheet_overrides}
</Types>'''


def _root_rels() -> str:
    return '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>'''


def _workbook_xml(sheet_names: list[str]) -> str:
    sheets_xml = "\n".join(
        f'<sheet name="{_xml(name)}" sheetId="{index}" r:id="rId{index}"/>'
        for index, name in enumerate(sheet_names, start=1)
    )
    return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">
<sheets>
{sheets_xml}
</sheets>
</workbook>'''


def _workbook_rels(sheet_count: int) -> str:
    rels = [
        f'<Relationship Id="rId{index}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{index}.xml"/>'
        for index in range(1, sheet_count + 1)
    ]
    rels.append(
        f'<Relationship Id="rId{sheet_count + 1}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>'
    )
    return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
{"".join(rels)}
</Relationships>'''


def _styles_xml() -> str:
    return '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<fonts count="2"><font><sz val="11"/><name val="Microsoft YaHei UI"/></font><font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Microsoft YaHei UI"/></font></fonts>
<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FF166534"/><bgColor indexed="64"/></patternFill></fill></fills>
<borders count="1"><border><left/><right/><top/><bottom/><diagonal/></border></borders>
<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
<cellXfs count="2"><xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/><xf numFmtId="0" fontId="1" fillId="2" borderId="0" xfId="0" applyFont="1" applyFill="1"/></cellXfs>
<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>'''


def _sheet_xml(rows: list[list[object]]) -> str:
    column_count = max((len(row) for row in rows), default=1)
    widths = "".join(
        f'<col min="{index}" max="{index}" width="{_column_width(rows, index - 1)}" customWidth="1"/>'
        for index in range(1, column_count + 1)
    )
    rows_xml = "\n".join(
        f'<row r="{row_index}">' +
        "".join(_cell_xml(row_index, col_index, value, row_index == 1) for col_index, value in enumerate(row, start=1)) +
        "</row>"
        for row_index, row in enumerate(rows, start=1)
    )
    return f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
<cols>{widths}</cols>
<sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>
<sheetData>
{rows_xml}
</sheetData>
</worksheet>'''


def _cell_xml(row_index: int, col_index: int, value: object, header: bool) -> str:
    ref = f"{_column_name(col_index)}{row_index}"
    style = ' s="1"' if header else ""
    if isinstance(value, bool):
        return f'<c r="{ref}" t="b"{style}><v>{1 if value else 0}</v></c>'
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return f'<c r="{ref}"{style}><v>{value}</v></c>'
    text = _xml("" if value is None else str(value))
    return f'<c r="{ref}" t="inlineStr"{style}><is><t>{text}</t></is></c>'


def _column_width(rows: Iterable[list[object]], column: int) -> int:
    max_len = 8
    for row in rows:
        if column < len(row):
            max_len = max(max_len, len(str(row[column])))
    return min(max(max_len + 2, 10), 42)


def _column_name(index: int) -> str:
    name = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        name = chr(65 + remainder) + name
    return name


def _xml(text: str) -> str:
    return html.escape(text, quote=True)


def _risk_level_cn(level: str) -> str:
    return {"low": "低", "medium": "中", "high": "高"}.get(level, level)


def _status_cn(status: str) -> str:
    return {
        "passed": "通过",
        "failed": "未通过",
        "timeout": "超时",
        "runtime_error": "运行错误",
    }.get(status, status)


def _style_tool_text(report: StudentReport) -> str:
    if not report.style:
        return ""
    return report.style.tool if report.style.available else "跳过"
