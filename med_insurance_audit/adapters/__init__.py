"""取数适配层。

三种真实取数形态最终都产出同一套内部结构：文件投递（本轮先落地）、
HIS Oracle 只读视图、医保平台 GET。协议与错误分类见 adapters/base.py。
"""

from .file_drop import discover_inbox, read_charge_lines, read_settlement_list

__all__ = ["discover_inbox", "read_charge_lines", "read_settlement_list"]
