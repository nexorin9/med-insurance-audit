"""限定备注解析测试：五类备注各一 + 无法解析一例。"""

from __future__ import annotations

import pytest

from med_insurance_audit.ruleset.limit_parser import UnparseableLimit, parse_limit


@pytest.mark.parametrize("note,kind,value", [
    ("限二线治疗用药", "second_line", "二线及以上"),
    ("限二级及以上医疗机构", "hospital_level", "二级及以上"),
    ("限儿童", "pediatric", "儿童"),
    ("限女性", "gender", "女"),
    ("限定频次:3次/住院周期", "frequency", "3"),
])
def test_five_limit_kinds(note, kind, value):
    cond = parse_limit(note)
    assert cond.kind == kind
    assert cond.value == value


def test_unparseable():
    with pytest.raises(UnparseableLimit):
        parse_limit("按统筹区另行规定")
    with pytest.raises(UnparseableLimit):
        parse_limit("")
