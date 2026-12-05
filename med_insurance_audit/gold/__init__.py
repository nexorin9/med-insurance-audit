"""金标准：人工标注 truth 的载入与校验。生成器数据不得进入本模块。"""

from .loader import GoldCase, discover_domain_cases, load_gold, summarize

__all__ = ["GoldCase", "load_gold", "summarize", "discover_domain_cases"]
