"""测试公共 fixture。

沙箱环境下 pytest 内置 tmp_path 的路径代理可能与宿主冲突（FileExistsError），
这里提供一个自建的临时目录 fixture：在项目 .pytest_tmp/ 下按测试名建独立目录。
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parent.parent / ".pytest_tmp"


@pytest.fixture
def tmp_path():
    """替代 pytest 内置 tmp_path：自建隔离目录，测试后清理。"""
    _ROOT.mkdir(parents=True, exist_ok=True)
    import uuid
    path = _ROOT / uuid.uuid4().hex
    path.mkdir(parents=True, exist_ok=True)
    yield path
    shutil.rmtree(path, ignore_errors=True)
