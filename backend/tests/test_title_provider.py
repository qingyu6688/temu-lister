"""仅通过模拟传输检查可选标题服务，不使用真实凭据、店铺和图片。"""

import base64
import json

import httpx
import pytest

from lister.database import Database
from lister.errors import UserError
from lister.settings import write_setting
from lister.title_provider import (
    MAX_RESPONSE_BYTES,
    SECRET,
    ProviderError,
    TitleProvider,
)

BASE = "https://example.invalid/api/v1"
KEY = "demo-title-credential"
TITLE = "Blue Floral Wall Tapestry"
JPEG = b"sample-cover"


@pytest.fixture
def db(tmp_path):
    database = Database(tmp_path)
    try:
        yield database
    finally:
        database.close()


@pytest.fixture
def requests():
    return []


def provider_for(db, requests, handler):
    def capture(request):
        requests.append(request)
        return handler(request)

    return TitleProvider(db, httpx.MockTransport(capture))


def test_defaults_and_missing_key_never_connect(db, requests):
    service = provider_for(db, requests, lambda _: pytest.fail("不应联网"))
    values = service.get()
    assert not values["hasKey"] and not values["ready"]
    assert values["baseUrl"] == "https://api.openai.com/v1"
    assert values["protocol"] == "responses" and values["model"] == ""
    assert values["maxLength"] == 250 and values["batchLimit"] == 10
    assert values["prompt"] and values["prompt"] == values["defaultPrompt"]
    service.save({"model": "demo"})
    with pytest.raises(ProviderError, match="密钥"):
        service.generate(JPEG)
    with pytest.raises(ProviderError, match="密钥"):
        service.models()
    assert not requests


def test_secret_is_independent_encrypted_and_bound_to_base(db, requests):
    with db.transaction() as conn:
        write_setting(conn, "miaoshou.app_secret", "独立的妙手测试值")
    service = provider_for(db, requests, lambda _: httpx.Response(200, json={"data": []}))
    saved = service.save({"baseUrl": BASE + "/", "apiKey": KEY, "model": "demo"})
    assert saved["baseUrl"] == BASE and saved["hasKey"] and saved["ready"]
    assert "apiKey" not in saved and KEY not in str(saved)
    stored = db.query("SELECT value FROM settings")
    assert all(KEY not in r["value"] for r in stored)
    assert all(KEY not in r["message"] for r in db.query("SELECT message FROM events"))
    changed = service.save({"baseUrl": BASE, "apiKey": "", "model": "new"})
    for other in ["https://other.invalid/v1", BASE + "/other", "http://localhost:90"]:
        with pytest.raises(UserError, match="更换"):
            service.save({"baseUrl": other})
        assert service.get() == changed
    assert service.models() == []
    assert requests[-1].headers["Authorization"] == f"Bearer {KEY}"
    service.save({"baseUrl": "https://other.invalid/v1", "apiKey": "demo-new"})
    service.models()
    assert requests[-1].headers["Authorization"] == "Bearer demo-new"
    saved = service.save({"clearKey": True})
    assert not saved["hasKey"] and not saved["ready"]
    assert not db.query("SELECT 1 FROM settings WHERE key = ?", (SECRET,))
    assert (
        db.query("SELECT value FROM settings WHERE key = 'miaoshou.app_secret'")[0][0]
        == "独立的妙手测试值"
    )


@pytest.mark.parametrize(
    "params",
    [
        {"baseUrl": "http://example.invalid/v1"},
        {"baseUrl": "http://localhost.example.invalid"},
        {"baseUrl": "https://demo:token@example.invalid"},
        {"baseUrl": BASE + "?token=demo"},
        {"baseUrl": BASE + "#demo"},
        {"baseUrl": "ftp://localhost/v1"},
        {"baseUrl": "http://localhost:65536"},
        {"baseUrl": ""},
        {"baseUrl": "https://a b"},
        {"maxLength": True},
        {"maxLength": 0},
        {"maxLength": 251},
        {"batchLimit": 51},
        {"batchLimit": 1.1},
        {"batchLimit": 0},
        {"model": 10},
        {"model": "a" * 257},
        {"prompt": " "},
        {"prompt": "文" * 4001},
        {"apiKey": "demo\nkey"},
        {"apiKey": KEY, "clearKey": True},
        {"clearKey": "false"},
        {"protocol": "other"},
    ],
)
def test_reject_invalid_config_without_changing_previous(db, requests, params):
    service = provider_for(db, requests, lambda _: pytest.fail("不应联网"))
    before = service.get()
    with pytest.raises(UserError):
        service.save(params)
    assert service.get() == before


@pytest.mark.parametrize(
    "address", ["http://127.0.0.1:1234/v1", "http://localhost", "http://[::1]:8080"]
)
def test_local_models_do_not_send_image_or_require_key(db, requests, address):
    models = {"data": [{"id": "zeta"}, {"id": "alpha"}, {"id": "alpha"}, None, {}, {"id": 1}]}
    service = provider_for(db, requests, lambda _: httpx.Response(200, json=models))
    assert not service.save({"baseUrl": address})["ready"]
    assert service.models() == ["alpha", "zeta"]
    with pytest.raises(ProviderError, match="模型"):
        service.generate(JPEG)
    assert service.save({"model": "alpha"})["ready"]
    (request,) = requests
    assert request.method == "GET" and str(request.url) == address + "/models"
    assert not request.content and "Authorization" not in request.headers


@pytest.mark.parametrize("protocol", ["responses", "chat"])
def test_only_sends_prompt_and_one_jpeg_once(db, requests, protocol):
    response = {
        "output": [
            {"type": "reasoning"},
            {"type": "message", "content": [{"type": "output_text", "text": "  " + TITLE}]},
        ]
    }
    if protocol == "chat":
        response = {"choices": [{"message": {"content": TITLE}, "finish_reason": "stop"}]}
    service = provider_for(db, requests, lambda _: httpx.Response(200, json=response))
    service.save(
        {
            "baseUrl": BASE,
            "model": "vision",
            "protocol": protocol,
            "apiKey": KEY,
            "prompt": "写英文商品标题",
            "maxLength": 103,
            "batchLimit": 1,
        }
    )
    assert service.generate(JPEG) == TITLE
    (request,) = requests
    assert request.method == "POST" and request.headers["Authorization"] == f"Bearer {KEY}"
    data = json.loads(request.content)
    assert KEY not in str(data) and data.pop("model") == "vision" and data.pop("store") is False
    url = "data:image/jpeg;base64," + base64.b64encode(JPEG).decode()
    if protocol == "chat":
        assert str(request.url) == BASE + "/chat/completions"
        (content,) = data.pop("messages")
        prompt, image = content["content"]
        assert prompt["type"] == "text" and image == {
            "type": "image_url",
            "image_url": {"url": url},
        }
        assert data.pop("max_completion_tokens") > 0
    else:
        assert str(request.url) == BASE + "/responses"
        (content,) = data.pop("input")
        prompt, image = content["content"]
        assert prompt["type"] == "input_text" and image == {"type": "input_image", "image_url": url}
        assert data.pop("max_output_tokens") > 0
    assert not data and content["role"] == "user"
    assert "103" in prompt["text"] and "写英文商品标题" in prompt["text"]


@pytest.mark.parametrize("code", [307, 401, 403, 404, 429, 500])
def test_no_redirect_no_retry_no_server_error_leak(db, requests, code):
    def fail(_):
        return httpx.Response(code, headers={"Location": BASE + "/login"}, json={"error": KEY})

    service = provider_for(db, requests, fail)
    service.save({"baseUrl": BASE, "model": "demo", "apiKey": KEY})
    with pytest.raises(ProviderError) as exc:
        service.generate(JPEG)
    assert KEY not in str(exc.value) and BASE not in str(exc.value)
    assert len(requests) == 1


@pytest.mark.parametrize(
    "error",
    [
        httpx.ReadTimeout(KEY),
        httpx.ConnectError(KEY),
        httpx.Response(200, content=b"x" * (MAX_RESPONSE_BYTES + 1)),
        httpx.Response(200, content=b"broken"),
        httpx.Response(200, json={"error": {"message": KEY}}),
        httpx.Response(200, json={"status": "incomplete", "output_text": TITLE}),
        httpx.Response(
            200, json={"output": [{"type": "message", "content": [{"type": "refusal"}]}]}
        ),
        httpx.Response(200, json={"output": [{"type": "message", "content": [None]}]}),
        httpx.Response(200, json={"output_text": False}),
        httpx.Response(200, json={"output_text": "   "}),
    ],
)
def test_bad_responses_stop_without_retry(db, requests, error):
    def fail(_):
        if isinstance(error, Exception):
            raise error
        return error

    service = provider_for(db, requests, fail)
    service.save({"baseUrl": BASE, "model": "demo", "apiKey": KEY})
    with pytest.raises(ProviderError) as exc:
        service.generate(JPEG)
    assert KEY not in str(exc.value) and len(requests) == 1


@pytest.mark.parametrize(
    "choice",
    [
        {"message": {"content": TITLE}, "finish_reason": "length"},
        {"message": {"content": TITLE, "refusal": "拒绝"}},
        {"message": {"content": []}},
        {"message": None},
    ],
)
def test_rejects_truncated_or_invalid_chat_choice(db, requests, choice):
    service = provider_for(db, requests, lambda _: httpx.Response(200, json={"choices": [choice]}))
    service.save({"baseUrl": BASE, "model": "demo", "apiKey": KEY, "protocol": "chat"})
    with pytest.raises(ProviderError):
        service.generate(JPEG)
    assert len(requests) == 1


@pytest.mark.parametrize("protocol", ["chat", "responses", "models"])
def test_protects_key_if_gateway_echoes_credentials_in_success(db, requests, protocol):
    leaked = f"diagnostic {KEY}"
    payload = {
        "choices": [{"message": {"content": leaked}}],
        "output_text": leaked,
        "data": [{"id": leaked}],
    }
    service = provider_for(db, requests, lambda _: httpx.Response(200, json=payload))
    service.save(
        {
            "baseUrl": BASE,
            "model": "demo",
            "apiKey": KEY,
            "protocol": "chat" if protocol == "chat" else "responses",
        }
    )
    with pytest.raises(ProviderError, match="敏感") as exc:
        if protocol == "models":
            service.models()
        else:
            service.generate(JPEG)
    assert KEY not in str(exc.value)
    assert len(requests) == 1


def test_local_address_change_requires_clear_and_sends_no_authorization(db, requests):
    service = provider_for(db, requests, lambda _: httpx.Response(200, json={"output_text": TITLE}))
    service.save({"baseUrl": BASE, "apiKey": KEY, "model": "local"})
    config = service.save({"baseUrl": "http://localhost:1234/v1", "clearKey": True})
    assert not config["hasKey"] and config["ready"]
    assert service.generate(JPEG) == TITLE
    assert "Authorization" not in requests[0].headers


def test_credentials_changed_during_model_read_do_not_mix_addresses(db, requests):
    def handler(_):
        if len(requests) == 1:
            service.save({"baseUrl": "https://other.invalid/v1", "apiKey": "demo-new"})
        return httpx.Response(200, json={"data": []})

    service = provider_for(db, requests, handler)
    service.save({"baseUrl": BASE, "apiKey": KEY})
    service.models()
    service.models()
    assert [(r.url.host, r.headers["Authorization"]) for r in requests] == [
        ("example.invalid", f"Bearer {KEY}"),
        ("other.invalid", "Bearer demo-new"),
    ]


def test_malformed_saved_secret_never_starts_request(db, requests):
    service = provider_for(db, requests, lambda _: pytest.fail("不应联网"))
    service.save({"baseUrl": BASE, "apiKey": KEY})
    with db.transaction() as conn:
        write_setting(conn, SECRET, "invalid")
    with pytest.raises(ProviderError, match="密钥"):
        service.models()
    assert not requests


def test_oversized_stream_stops_reading_immediately(db, requests):
    def body():
        yield b" " * MAX_RESPONSE_BYTES
        yield b"x"
        pytest.fail("超限后不应继续接收数据")

    service = provider_for(db, requests, lambda _: httpx.Response(200, content=body()))
    service.save({"baseUrl": BASE, "apiKey": KEY})
    with pytest.raises(ProviderError, match="过大"):
        service.models()
    assert len(requests) == 1
