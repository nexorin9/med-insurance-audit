"""幂等测试：同键重跑既有包字节不变、复核表变更后出到新目录、旧包保留。"""

from __future__ import annotations

from med_insurance_audit.export.idempotency import (
    package_id, plan_package, review_fingerprint,
)


def test_package_id_stable():
    assert package_id("2026-03", "abc", "rev1") == package_id("2026-03", "abc", "rev1")
    assert package_id("2026-03", "abc", "rev1") != package_id("2026-03", "abd", "rev1")


def test_same_key_not_overwrite(tmp_path):
    state1 = plan_package(tmp_path, "2026-03", "fp1")
    state1.directory.mkdir(parents=True)
    (state1.directory / "结论明细.csv").write_text("原内容", encoding="utf-8")
    before = state1.sha256_of("结论明细.csv")

    state2 = plan_package(tmp_path, "2026-03", "fp1")
    assert state2.exists is True
    assert state2.directory == state1.directory
    # 合法幂等：不覆盖，既有包字节不变
    assert state2.sha256_of("结论明细.csv") == before


def test_review_change_new_directory(tmp_path):
    review = tmp_path / "复核表.csv"
    review.write_text("结论id,审核结论\nL1|1|R1,通过\n", encoding="utf-8")
    fp = review_fingerprint(review)

    state_old = plan_package(tmp_path, "2026-03", "fp1")
    state_old.directory.mkdir(parents=True)
    (state_old.directory / "f.txt").write_text("旧包", encoding="utf-8")

    state_new = plan_package(tmp_path, "2026-03", "fp1", review_csv=review)
    assert state_new.exists is False
    assert state_new.directory != state_old.directory
    assert state_old.directory.exists() and (state_old.directory / "f.txt").read_text(encoding="utf-8") == "旧包"


def test_no_review_fingerprint():
    assert review_fingerprint(None) == "no-review"
