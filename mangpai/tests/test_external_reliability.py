# -*- coding: utf-8 -*-
"""批次15：外部服务可靠性，全部使用本地 HTTP 或 mock。"""
import http.client
import json
import logging
import urllib.error
import urllib.request

import pytest

from mangpai.engine import MangpaiEngine
from mangpai.subjective import llm_backend as lb
from mangpai.subjective import llm_channel as lc
from mangpai.subjective import narrative


class _Response:
    def __init__(self, body):
        self.body = body if isinstance(body, bytes) else json.dumps(body).encode()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self, n=-1):
        return self.body if n is None or n < 0 else self.body[:n]


@pytest.fixture(autouse=True)
def _clean_external_env(monkeypatch, tmp_path):
    for name in ('MANGPAI_LLM_BASE_URL', 'MANGPAI_LLM_TIMEOUT', 'MANGPAI_LLM_RETRIES',
                 'MANGPAI_LLM_MAX_TOKENS', 'MANGPAI_LLM_CONTEXT', 'MANGPAI_LLM_ENV_FILE'):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv('MANGPAI_USE_LLM', '1')
    monkeypatch.setenv('MANGPAI_LLM_API_KEY', 'sk-file')
    monkeypatch.setattr(lb, '_PROJECT_ENV_FILE', tmp_path / 'missing.env')


def _llm_response(raw):
    return {'text': raw, 'usage': {}, 'cost_cny': None,
            'price_tier': 'offpeak', 'elapsed_s': 0.0, 'model': 'mock'}


def _reading(conclusion='平稳', basis=None):
    return {d: {'conclusion': conclusion, 'basis': basis or [], 'confidence': '低'}
            for d in lc.DIMENSIONS}


def test_suite_blocks_external_http():
    with pytest.raises(AssertionError, match='测试禁止非本机网络请求'):
        urllib.request.urlopen('https://example.invalid', timeout=0.01)


def test_safe_compute_warning_is_sanitized(caplog):
    def boom():
        raise RuntimeError('sensitive-local-marker')

    engine = MangpaiEngine({'bazi': {
        'year': '甲子', 'month': '乙丑', 'day': '丙寅', 'hour': '丁卯'},
        'input': {'gender': '男'}})
    with caplog.at_level(logging.WARNING, logger='mangpai.engine'):
        assert engine._safe_compute('hunyin', boom) is None
    assert 'RuntimeError' in caplog.text
    assert '.py:' in caplog.text
    assert 'sensitive-local-marker' not in caplog.text
    assert 'Traceback' not in caplog.text


def test_env_utf8_bom_key_is_read(tmp_path, monkeypatch):
    path = tmp_path / 'bom.env'
    path.write_text('MANGPAI_LLM_API_KEY=sk-file\n', encoding='utf-8-sig')
    monkeypatch.setenv('MANGPAI_LLM_ENV_FILE', str(path))
    monkeypatch.delenv('MANGPAI_LLM_API_KEY')
    assert lb._load_api_key() == 'sk-file'


def test_env_bad_encoding_falls_back_without_leaking_error(tmp_path, monkeypatch, caplog):
    path = tmp_path / 'gbk.env'
    path.write_bytes('# 中文注释\n'.encode('gbk'))
    monkeypatch.setenv('MANGPAI_LLM_ENV_FILE', str(path))
    assert lb._env_value('MISSING', 'fallback') == 'fallback'
    assert 'UnicodeError' not in caplog.text


def test_max_tokens_and_context_limit(monkeypatch):
    monkeypatch.setenv('MANGPAI_LLM_MAX_TOKENS', '2048')
    seen = []
    monkeypatch.setattr(urllib.request, 'urlopen',
                        lambda req, timeout=None: seen.append(req) or _Response({
                            'choices': [{'message': {'content': '{}'}}], 'usage': {}}))
    lb.call_deepseek('S', 'U')
    assert json.loads(seen[0].data)['max_tokens'] == 2048
    monkeypatch.setenv('MANGPAI_LLM_CONTEXT', '16')
    with pytest.raises(lb.LLMBackendError, match='上下文不足'):
        lb.call_deepseek('S', 'U')
    assert len(seen) == 1


@pytest.mark.parametrize('host', ['localhost', '127.0.0.1', '192.168.1.50'])
def test_local_and_private_endpoints_bypass_proxy(host, monkeypatch):
    monkeypatch.setenv('MANGPAI_LLM_BASE_URL', f'http://{host}:8000/v1/chat/completions')
    calls = []

    class Opener:
        def open(self, req, timeout=None):
            calls.append((req, timeout))
            return _Response({'choices': [{'message': {'content': '{}'}}], 'usage': {}})

    monkeypatch.setattr(urllib.request, 'build_opener', lambda *args: Opener())
    monkeypatch.setattr(urllib.request, 'urlopen',
                        lambda *a, **kw: (_ for _ in ()).throw(AssertionError('走了系统代理')))
    lb.call_deepseek('S', 'U')
    assert len(calls) == 1


@pytest.mark.parametrize('name,value', [
    ('MANGPAI_LLM_TIMEOUT', 'inf'), ('MANGPAI_LLM_TIMEOUT', 'nan'),
    ('MANGPAI_LLM_TIMEOUT', '-1'), ('MANGPAI_LLM_RETRIES', '-1'),
    ('MANGPAI_LLM_RETRIES', '99'),
])
def test_invalid_timeout_and_retries_use_safe_default(name, value, monkeypatch):
    monkeypatch.setenv(name, value)
    calls = []
    if name == 'MANGPAI_LLM_RETRIES':
        monkeypatch.setattr(lb.time, 'sleep', lambda seconds: None)

        def fail(req, timeout=None):
            calls.append(timeout)
            raise urllib.error.HTTPError(req.full_url, 500, 'mock', {}, None)
        monkeypatch.setattr(urllib.request, 'urlopen', fail)
        with pytest.raises(lb.LLMBackendError, match='HTTP 500'):
            lb.call_deepseek('S', 'U')
        assert len(calls) == 3
    else:
        monkeypatch.setattr(urllib.request, 'urlopen',
                            lambda req, timeout=None: calls.append(timeout) or _Response({
                                'choices': [{'message': {'content': '{}'}}], 'usage': {}}))
        assert lb.call_deepseek('S', 'U')['text'] == '{}'
        assert calls == [120.0]


def test_http_200_non_json_is_not_retried(monkeypatch):
    calls = []
    monkeypatch.setattr(lb.time, 'sleep', lambda seconds: None)
    monkeypatch.setattr(urllib.request, 'urlopen',
                        lambda req, timeout=None: calls.append(1) or _Response(b'<html>bad</html>'))
    with pytest.raises(lb.LLMBackendError, match='非 JSON'):
        lb.call_deepseek('S', 'U')
    assert len(calls) == 1


def test_response_body_has_size_limit(monkeypatch):
    monkeypatch.setattr(urllib.request, 'urlopen',
                        lambda req, timeout=None: _Response(b'x' * 2_000_001))
    with pytest.raises(lb.LLMBackendError, match='响应过大'):
        lb.call_deepseek('S', 'U', retries=0)


def test_content_parts_are_joined(monkeypatch):
    body = {'choices': [{'message': {'content': [{'text': '{"a":'}, {'text': '1}'}]}}],
            'usage': {}}
    monkeypatch.setattr(urllib.request, 'urlopen', lambda req, timeout=None: _Response(body))
    assert lb.call_deepseek('S', 'U')['text'] == '{"a":1}'


def test_incomplete_read_is_backend_error(monkeypatch):
    def broken(req, timeout=None):
        raise http.client.IncompleteRead(b'{}', 10)
    monkeypatch.setattr(urllib.request, 'urlopen', broken)
    with pytest.raises(lb.LLMBackendError, match='网络错误'):
        lb.call_deepseek('S', 'U', retries=0)


@pytest.mark.parametrize('raw', [
    '[]', '{"性格":"中等"}',
    json.dumps(_reading()) + ' ' * 17_000,
    '{"n":' + '1' * 5000 + '}',
])
def test_bad_or_oversized_llm_output_degrades(raw, monkeypatch):
    monkeypatch.setattr(lc, 'call_deepseek', lambda *a, **kw: _llm_response(raw))
    out = lc.render_structured_reading({'bazi': {}, 'input': {}})
    assert out.startswith('[LLM 输出非合法 JSON')


def test_response_format_prefix_is_strictly_accepted(monkeypatch):
    raw = '{"type":"json_object"}\n' + json.dumps(_reading())
    monkeypatch.setattr(lc, 'call_deepseek', lambda *a, **kw: _llm_response(raw))
    out = lc.render_structured_reading({'bazi': {}, 'input': {}})
    assert not out.startswith('[LLM 输出非合法 JSON')


def test_response_format_prefix_still_rejects_trailing_junk(monkeypatch):
    raw = '{"type":"json_object"} trailing'
    monkeypatch.setattr(lc, 'call_deepseek', lambda *a, **kw: _llm_response(raw))
    out = lc.render_structured_reading({'bazi': {}, 'input': {}})
    assert out.startswith('[LLM 输出非合法 JSON')


    raw = json.dumps(_reading()) + '\n' + json.dumps(_reading())
    monkeypatch.setattr(lc, 'call_deepseek', lambda *a, **kw: _llm_response(raw))
    out = lc.render_structured_reading({'bazi': {}, 'input': {}})
    assert out.startswith('[LLM 输出非合法 JSON')




@pytest.mark.parametrize('text', [
    '丈夫有三个', '与女人只能处到三份情', '一生要嫁三任',
    '头一段顶多一年', '每段不过两载',
])
def test_numeric_variants_cannot_escape_validation(text):
    report = narrative.validate_narrative_numbers(text, {'summary': '共1步大运'})
    assert not report['ok'], text


def test_legacy_channel_rejects_redline_in_mark_and_reject(monkeypatch):
    monkeypatch.setattr(narrative, '_call_llm',
                        lambda *a, **kw: '你这命寿元不长，大限将至，早逝之象。')
    for mode in ('mark', 'reject'):
        out = narrative.render_hao_narrative({}, call_llm=True, validate=mode)
        assert '早逝之象' not in out and '拦截' in out


def test_legacy_channel_type_error_degrades(monkeypatch):
    monkeypatch.setattr(narrative, '_call_llm',
                        lambda *a, **kw: (_ for _ in ()).throw(TypeError('missing key')))
    out = narrative.render_hao_narrative({}, call_llm=True)
    assert out.startswith('[LLM 不可用')


def test_display_sanitize_disables_llm_links_mentions_and_details():
    payload = '[点击](https://evil.example/pay) <at id=all></at>'
    data = _reading(payload, [payload])
    validation = {'ok': False, 'violations': [{'layer': 'L1', 'detail': payload}]}
    out = lc.format_reading(data, validation, None)
    assert '](https://' not in out and '<at' not in out and '</at>' not in out


def test_render_structured_reading_default_shows_telemetry(monkeypatch):
    data = _reading()
    response = _llm_response(json.dumps(data))
    response.update({
        'usage': {'prompt_tokens': 10, 'completion_tokens': 5},
        'cost_cny': 0.01,
        'model': 'ft:private-model',
    })
    monkeypatch.setattr(lc, 'call_deepseek', lambda *args, **kwargs: response)
    out = lc.render_structured_reading({'caiming': {}, 'guanming': {}}, validate='off')
    assert 'model=ft:private-model' in out and 'cost≈' in out


def test_basis_count_length_and_depth_are_bounded():
    data = _reading()
    data['性格']['basis'] = ['a.' * 8 + 'x'] + ['missing'] * 20
    report = lc.validate_reading(data, {}, {})
    assert any('超过20条' in v['detail'] for v in report['violations'])
    assert any('层级过深' in v['detail'] for v in report['violations'])


def test_llm_backend_failure_is_logged_without_prompt(monkeypatch, caplog):
    def unavailable(*args, **kwargs):
        raise lb.LLMBackendError('HTTP 402')
    monkeypatch.setattr(lc, 'call_deepseek', unavailable)
    with caplog.at_level(logging.WARNING, logger='mangpai.subjective.llm_channel'):
        out = lc.render_structured_reading({'bazi': {}, 'input': {}})
    assert out.startswith('[LLM 不可用') and 'HTTP 402' in caplog.text


















def test_retry_after_header_controls_delay(monkeypatch):
    calls = []
    sleeps = []

    def transport(req, timeout=None):
        calls.append(1)
        if len(calls) == 1:
            raise urllib.error.HTTPError(req.full_url, 429, 'limited',
                                         {'Retry-After': '7'}, None)
        return _Response({'choices': [{'message': {'content': '{}'}}], 'usage': {}})

    monkeypatch.setattr(urllib.request, 'urlopen', transport)
    monkeypatch.setattr(lb.time, 'sleep', lambda seconds: sleeps.append(seconds))
    assert lb.call_deepseek('S', 'U', retries=1)['text'] == '{}'
    assert sleeps == [7.0]


def test_total_budget_stops_before_another_retry(monkeypatch):
    calls = []
    monkeypatch.setattr(lb.time, 'monotonic', lambda: next(times))
    times = iter([0.0, 0.0, 0.0, 2.0, 2.0])
    monkeypatch.setattr(urllib.request, 'urlopen',
                        lambda req, timeout=None: calls.append(1) or (_ for _ in ()).throw(
                            urllib.error.URLError('offline')))
    with pytest.raises(lb.LLMBackendError, match='总超时'):
        lb.call_deepseek('S', 'U', timeout=1, retries=1)
    assert len(calls) == 1
