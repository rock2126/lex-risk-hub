"""_R 请求垫片的缺省语义测试

回归背景（live/dev 实测发现）:
- UpdateUser 读 middle_name（HTTP 模型未定义）→ AttributeError
- 修 None 缺省后 request.agent > 0 → TypeError
垫片契约: 未提供的字段读出 0（falsy、可数值比较）；HasField 仅在显式提供非 None 值时为 True。
"""
import os
import sys
from unittest.mock import MagicMock

# http_utils 模块级依赖 fastapi，单测环境无需真实安装
sys.modules.setdefault('fastapi', MagicMock())

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'server'))

from http_utils import _R


class TestRShim:
    def test_present_field(self):
        r = _R(login=123, name="joker")
        assert r.login == 123
        assert r.name == "joker"

    def test_absent_field_returns_zero(self):
        r = _R(login=123)
        assert r.middle_name == 0          # 曾抛 AttributeError
        assert not r.middle_name           # falsy，`if request.x:` 守卫成立

    def test_absent_field_numeric_comparison(self):
        r = _R(login=123)
        assert not (r.agent > 0)           # None 缺省时曾抛 TypeError
        assert not (r.limit_orders > 0)

    def test_explicit_none_normalized_on_attribute(self):
        r = _R(login=123, agent=None)      # Optional 请求字段显式传 None
        assert r.agent == 0
        assert not (r.agent > 0)

    def test_hasfield_semantics(self):
        r = _R(login=123, agent=None)
        assert r.HasField("login")         # 显式提供非 None
        assert not r.HasField("agent")     # 显式 None = 未提供
        assert not r.HasField("middle_name")  # 完全未提供

    def test_private_attr_still_raises(self):
        r = _R(login=123)
        try:
            r._nonexistent
            assert False, "私有属性应抛 AttributeError"
        except AttributeError:
            pass
