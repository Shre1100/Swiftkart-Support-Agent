from types import SimpleNamespace

import pytest

from app.llm import GroqLLM, LLMCache


class FakeAPIError(Exception):
    def __init__(self, status_code, retry_after=None):
        self.status_code = status_code
        if retry_after is not None:
            self.response = SimpleNamespace(headers={"retry-after": str(retry_after)})


class FakeClient:
    """Mimics client.chat.completions.create(...). First `fail_times` calls raise `error`."""

    def __init__(self, fail_times=0, error=None, reply='{"ok": true}'):
        self.calls, self.fail_times, self.error, self.reply = 0, fail_times, error, reply
        self.chat = SimpleNamespace(completions=SimpleNamespace(create=self._create))

    def _create(self, **kwargs):
        self.calls += 1
        self.last_kwargs = kwargs
        if self.calls <= self.fail_times:
            raise self.error
        return SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=self.reply))])


MSG = [{"role": "user", "content": "hi"}]


def make(client, cache=None, retries=3, **kw):
    kw.setdefault("sleep", lambda s: None)
    return GroqLLM("k", "m", cache=cache, client=client, max_retries=retries, **kw)


def test_cache_prevents_second_api_call(tmp_path):
    client = FakeClient()
    llm = make(client, LLMCache(tmp_path))
    assert llm.complete(MSG) == llm.complete(MSG)
    assert client.calls == 1
    # a brand-new object (like a restart) still hits the on-disk cache
    client2 = FakeClient()
    assert make(client2, LLMCache(tmp_path)).complete(MSG) == '{"ok": true}'
    assert client2.calls == 0


def test_different_prompt_is_not_a_cache_hit(tmp_path):
    client = FakeClient()
    llm = make(client, LLMCache(tmp_path))
    llm.complete(MSG)
    llm.complete([{"role": "user", "content": "different"}])
    assert client.calls == 2


def test_rate_limit_is_retried_then_succeeds():
    client = FakeClient(fail_times=2, error=FakeAPIError(429))
    assert make(client).complete(MSG) == '{"ok": true}'
    assert client.calls == 3


def test_gives_up_after_max_retries():
    client = FakeClient(fail_times=99, error=FakeAPIError(429))
    with pytest.raises(FakeAPIError):
        make(client, retries=2).complete(MSG)
    assert client.calls == 3


def test_non_retryable_error_fails_immediately():
    client = FakeClient(fail_times=99, error=FakeAPIError(400))
    with pytest.raises(FakeAPIError):
        make(client).complete(MSG)
    assert client.calls == 1


def test_reasoning_effort_and_limits_are_sent_only_when_configured():
    c = FakeClient()
    make(c, reasoning_effort="low", max_tokens=900).complete(MSG)
    assert c.last_kwargs["reasoning_effort"] == "low" and c.last_kwargs["max_tokens"] == 900
    assert c.last_kwargs["response_format"] == {"type": "json_object"}
    c2 = FakeClient()
    make(c2, json_mode=False).complete(MSG)
    assert "reasoning_effort" not in c2.last_kwargs and "response_format" not in c2.last_kwargs


def test_calls_are_spaced_by_min_interval():
    sleeps = []
    llm = make(FakeClient(), min_interval=5, clock=lambda: 100.0, sleep=sleeps.append)
    llm.complete([{"role": "user", "content": "one"}])
    llm.complete([{"role": "user", "content": "two"}])
    assert sleeps == [5.0]               # the first call is free, the second waits


def test_cached_calls_are_not_throttled(tmp_path):
    sleeps = []
    llm = make(FakeClient(), LLMCache(tmp_path), min_interval=5, clock=lambda: 100.0, sleep=sleeps.append)
    llm.complete(MSG)
    llm.complete(MSG)
    assert sleeps == []


def test_retry_after_header_is_respected():
    sleeps = []
    client = FakeClient(fail_times=1, error=FakeAPIError(429, retry_after=7))
    make(client, sleep=sleeps.append).complete(MSG)
    assert sleeps == [7.0]


def test_very_long_retry_after_fails_fast_instead_of_hanging():
    sleeps = []
    client = FakeClient(fail_times=99, error=FakeAPIError(429, retry_after=3600))   # e.g. daily limit
    with pytest.raises(FakeAPIError):
        make(client, sleep=sleeps.append).complete(MSG)
    assert sleeps == [] and client.calls == 1
