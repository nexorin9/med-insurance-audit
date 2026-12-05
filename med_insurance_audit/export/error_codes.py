"""错误码映射表（id42）：四类错态的文案与下一步动作，来自映射表而非硬编码在模板里。

四类：model（模型不可达）/ missing-column（字段缺失）/ catalog-unregistered（目录未登记）
/ report-failed（上报失败）。每条含 description（注入到模板 {{...}} 占位）与 action。
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ErrorSpec:
    code: str
    description_template: str
    action: str
    data_state: str = "error"


ERROR_SPECS: dict[str, ErrorSpec] = {
    "ERR_MODEL_UNREACHABLE": ErrorSpec(
        "ERR_MODEL_UNREACHABLE",
        "{uncovered_count} 条语义类规则未执行（模型不可达）；未判定不等于合规。",
        "检查 $MODEL_BASE_URL / $MODEL_API_KEY 后重跑，或接受确定性层结论并在复核表标注未覆盖",
    ),
    "ERR_COLUMN_MISSING": ErrorSpec(
        "ERR_COLUMN_MISSING",
        "缺少列 {column}：导出表结构与本院口径不一致，本批未进入判定。",
        "让信息科按字段规范重新导出，确认列名后重跑 run",
    ),
    "ERR_CATALOG_UNREGISTERED": ErrorSpec(
        "ERR_CATALOG_UNREGISTERED",
        "目录版本 {catalog_version} 未登记，限定类 {rule_count} 条规则判为不可判定。",
        "在 catalog.csv 登记该目录版本后重跑 ruleset-check",
    ),
    "ERR_REPORT_FAILED": ErrorSpec(
        "ERR_REPORT_FAILED",
        "医保平台回执 {error_code}，已重试 {retry_count} 次；结论留在本机，状态 pending_report。",
        "检查 $NHSA_PLATFORM_TOKEN 与网络后执行 report-to-platform 幂等补报",
    ),
}


def render_error(code: str, **kwargs) -> dict[str, str]:
    """按错误码取文案并填模板变量。"""
    spec = ERROR_SPECS.get(code)
    if spec is None:
        return {"code": code, "description": f"未知错误：{code}", "action": "查看 export_error.txt"}
    try:
        description = spec.description_template.format(**kwargs)
    except KeyError:
        description = spec.description_template
    return {"code": spec.code, "description": description, "action": spec.action}
