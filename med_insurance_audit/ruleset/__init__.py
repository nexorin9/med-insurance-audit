"""规则集层：条款原文 → 判定算子 → 所需字段 → 结论等级。

规则集是本产品的业务内核载体，由医保办政策岗维护；每条规则都必须带
政策条款原文与依据锚点，没有依据的规则不允许装载。
"""

from .loader import Rule, RuleSet, load_ruleset

__all__ = ["Rule", "RuleSet", "load_ruleset"]
