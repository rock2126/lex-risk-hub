import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), 'server'))

from http_utils import RpcRequestProxy


class TestRpcRequestProxy:
    def test_present_field(self):
        r = RpcRequestProxy(login=123, name="joker")
        assert r.login == 123
        assert r.name == "joker"

    def test_absent_field_returns_zero(self):
        r = RpcRequestProxy(login=123)
        assert r.middle_name == 0
        assert not r.middle_name

    def test_absent_field_numeric_comparison(self):
        r = RpcRequestProxy(login=123)
        assert not (r.agent > 0)
        assert not (r.limit_orders > 0)

    def test_explicit_none_normalized_on_attribute(self):
        r = RpcRequestProxy(login=123, agent=None)
        assert r.agent == 0
        assert not (r.agent > 0)

    def test_hasfield_semantics(self):
        r = RpcRequestProxy(login=123, agent=None)
        assert r.HasField("login")
        assert not r.HasField("agent")
        assert not r.HasField("middle_name")

    def test_private_attr_still_raises(self):
        r = RpcRequestProxy(login=123)
        try:
            r._nonexistent
            assert False, "私有属性应抛 AttributeError"
        except AttributeError:
            pass
