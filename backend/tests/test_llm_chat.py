from types import SimpleNamespace

from app.llm import GroqLLM, LLMCache
from tests.test_llm import FakeClient

TOOLS = [{"type": "function", "function": {"name": "x", "parameters": {"type": "object", "properties": {}}}}]
MSG = [{"role": "user", "content": "hi"}]


class ToolClient(FakeClient):
    def _create(self, **kwargs):
        self.calls += 1
        self.last_kwargs = kwargs
        call = SimpleNamespace(id="call_1", function=SimpleNamespace(name="search_policy", arguments='{"query":"q"}'))
        msg = SimpleNamespace(content=None, tool_calls=[call])
        return SimpleNamespace(choices=[SimpleNamespace(message=msg)])


def make(client, cache=None):
    return GroqLLM("k", "m", cache=cache, client=client, sleep=lambda s: None, reasoning_effort="low")


def test_chat_parses_tool_calls_and_sends_tools_without_json_mode():
    c = ToolClient()
    out = make(c).chat(MSG, TOOLS)
    assert out == {"content": "", "tool_calls": [{"id": "call_1", "name": "search_policy", "arguments": '{"query":"q"}'}]}
    assert c.last_kwargs["tools"] == TOOLS and c.last_kwargs["tool_choice"] == "auto"
    assert "response_format" not in c.last_kwargs and c.last_kwargs["reasoning_effort"] == "low"


def test_chat_replies_are_cached(tmp_path):
    c = ToolClient()
    llm = make(c, LLMCache(tmp_path))
    assert llm.chat(MSG, TOOLS) == llm.chat(MSG, TOOLS)
    assert c.calls == 1
    assert make(ToolClient(), LLMCache(tmp_path)).chat(MSG, TOOLS)["tool_calls"][0]["name"] == "search_policy"


def test_tool_choice_is_sent_and_part_of_the_cache_key(tmp_path):
    c = ToolClient()
    cache = LLMCache(tmp_path)
    GroqLLM("k", "m", cache=cache, client=c, sleep=lambda s: None, tool_choice="required").chat(MSG, TOOLS)
    assert c.last_kwargs["tool_choice"] == "required"
    c2 = ToolClient()
    GroqLLM("k", "m", cache=cache, client=c2, sleep=lambda s: None, tool_choice="auto").chat(MSG, TOOLS)
    assert c2.calls == 1                                                  # different setting: not a cache hit
