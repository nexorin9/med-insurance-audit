"""授权匹配测试：owner 直通、具体段命中、父节点被子节点覆盖、整路径未命中默认拒、三级角色差异。"""

from __future__ import annotations

from med_insurance_audit.ruleset.authorization import AuthorizationTree
from med_insurance_audit.delivery.authorize import Authorizer


def _tree():
    tree = AuthorizationTree()
    tree.add_rule("医保办", "结论", True, "OWNER")
    tree.add_rule("审核员", "结论", True, "PARENT")
    tree.add_rule("审核员", "结论.清单号", True, "REVIEWER-LISTNO")
    tree.add_rule("第三方", "结论", True, "PARENT")
    tree.add_rule("第三方", "结论.清单号", False, "DENY-LISTNO")
    tree.add_rule("第三方", "结论.结论等级", True, "THIRD-VERDICT")
    return Authorizer(tree)


def test_owner_bypass():
    assert _tree().can_access("医保办", "患者标识.姓名").allowed is True
    assert _tree().can_access("审核员", "任意", owner=True).allowed is True


def test_specific_segment_hit():
    d = _tree().can_access("审核员", "结论.清单号")
    assert d.allowed and d.rule_id == "REVIEWER-LISTNO"


def test_child_overrides_parent():
    assert _tree().can_access("第三方", "结论.清单号").allowed is False


def test_default_deny():
    assert _tree().can_access("审核员", "患者标识.姓名").allowed is False


def test_three_role_difference():
    a = _tree()
    assert a.can_access("审核员", "结论.清单号").allowed is True
    assert a.can_access("第三方", "结论.清单号").allowed is False
    assert a.can_access("第三方", "结论.结论等级").allowed is True
