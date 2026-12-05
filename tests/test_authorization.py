"""授权树测试：owner 直通、具体段命中、父节点被子节点覆盖、整路径未命中默认拒。"""

from __future__ import annotations

from med_insurance_audit.ruleset.authorization import AuthorizationTree, compile_authorization


def test_owner_bypass():
    tree = AuthorizationTree()
    assert tree.can_access("医保办", "结论.清单号", owner=False).allowed is True
    assert tree.can_access("审核员", "任意路径", owner=True).allowed is True


def test_specific_segment_hit():
    tree = AuthorizationTree()
    tree.add_rule("审核员", "结论.清单号", True, "R1")
    decision = tree.can_access("审核员", "结论.清单号")
    assert decision.allowed is True
    assert decision.rule_id == "R1"
    assert decision.matched_path == "结论.清单号"


def test_child_overrides_parent():
    tree = AuthorizationTree()
    tree.add_rule("第三方", "结论", True, "R-PARENT")
    tree.add_rule("第三方", "结论.清单号", False, "R-CHILD")
    assert tree.can_access("第三方", "结论.清单号").allowed is False
    assert tree.can_access("第三方", "结论.结论等级").allowed is True


def test_default_deny_on_no_match():
    tree = AuthorizationTree()
    tree.add_rule("审核员", "结论.清单号", True)
    decision = tree.can_access("审核员", "患者标识.姓名")
    assert decision.allowed is False
    assert "默认拒" in decision.reason


def test_compile_from_document():
    tree = compile_authorization({
        "authorization": {
            "审核员": [{"path": "结论.结论等级", "allow": True, "id": "A1"}],
        }
    })
    assert tree.can_access("审核员", "结论.结论等级").allowed
