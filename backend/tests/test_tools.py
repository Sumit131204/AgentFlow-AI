import httpx
import pytest
from pydantic import ValidationError

from app import tools
from app.tools import RetrievalError, ToolCall, call_for, dispatch

URL = "https://example.org/page"
NEXT = "https://example.org/next"


@pytest.mark.parametrize(
    "url",
    [
        "file:///tmp/a",
        "https://user:pwd@example.org/",
        "http://example.org:8080/",
        "https://example.org/#x",
        "fixture://unknown",
        "http://example.org\\@localhost/",
    ],
)
def test_invalid_url(url: str) -> None:
    with pytest.raises(ValidationError):
        call_for(url)


def test_scope() -> None:
    with pytest.raises(ValidationError):
        ToolCall.model_validate({"name": "shell", "url": URL})
    with pytest.raises(RetrievalError):
        dispatch(call_for(URL), [NEXT], 2)
    with pytest.raises(RetrievalError):
        dispatch(ToolCall(name="fixture", url=URL), [URL], 2)


@pytest.mark.parametrize(
    "address",
    [
        "127.0.0.1",
        "10.0.0.1",
        "169.254.169.254",
        "168.63.129.16",
        "0.0.0.0",
        "::1",
        "::ffff:127.0.0.1",
        "fe80::1",
        "fd00::1",
        "2001:db8::1",
        "224.0.0.1",
        "100.64.0.1",
        "64:ff9b::7f00:1",
    ],
)
@pytest.mark.parametrize("host", ["2130706433", "0x7f000001", "example.org"])
def test_dns_rejection(monkeypatch: pytest.MonkeyPatch, address: str, host: str) -> None:
    async def dns(*args: object) -> list[str]:
        return ["8.8.8.8", address]

    monkeypatch.setattr(tools, "resolve", dns)
    monkeypatch.setattr(httpx, "AsyncClient", lambda **kw: pytest.fail("unexpected connection"))
    url = f"http://{host}/"
    with pytest.raises(RetrievalError, match="blocked_destination"):
        dispatch(call_for(url), [url], 1)


@pytest.mark.parametrize(
    "case",
    [
        "html",
        "decimal_cap",
        "scope",
        "rebind",
        "large",
        "encoding",
        "binary",
        "bad",
        "timeout",
        "loop",
    ],
)
def test_transport(monkeypatch: pytest.MonkeyPatch, case: str) -> None:
    resolved = []

    async def dns(host: str, port: int) -> list[str]:
        resolved.append(host)
        return ["127.0.0.1" if case == "rebind" and len(resolved) > 1 else "8.8.8.8"]

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "8.8.8.8" and request.headers["host"] == "example.org"
        assert (
            request.extensions["sni_hostname"] == "example.org" and "cookie" not in request.headers
        )
        if case == "timeout":
            raise httpx.ReadTimeout("hidden")
        if request.url.path == "/page" or case == "loop":
            return httpx.Response(302, headers={"location": NEXT, "set-cookie": "secret=test"})
        headers = {"content-type": "image/png" if case == "binary" else "text/html"}
        if case == "encoding":
            headers["content-encoding"] = "gzip"
        raw = {"large": b"x" * (tools.MAX_BYTES + 1), "bad": b"\xff"}.get(
            case, b"<script>bad</script><p>Good</p>"
        )
        if case == "decimal_cap":
            raw = b"x" * 15977 + b" The observed value 12.9 units"
        return httpx.Response(200, headers=headers, stream=httpx.ByteStream(raw))

    client = httpx.AsyncClient
    monkeypatch.setattr(tools, "resolve", dns)
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(respond), **kw)
    )
    if case == "decimal_cap":
        assert dispatch(call_for(URL), [URL, NEXT], 2).text.endswith("observed value")
    elif case == "html":
        result = dispatch(call_for(URL), [URL, NEXT], 2)
        assert result.text == "Good" and result.redirects == 1 and result.final_url == NEXT
    else:
        with pytest.raises(RetrievalError):
            dispatch(call_for(URL), [URL] if case == "scope" else [URL, NEXT], 2)


@pytest.mark.parametrize("fail", [True, False])
def test_query_logging(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture, fail: bool
) -> None:
    import logging

    caplog.set_level(logging.INFO, logger="httpx")
    urls = [URL + "?query=private_first", NEXT + "?query=private_second"]

    async def dns(*args: object) -> list[str]:
        return ["8.8.8.8"]

    def respond(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/page":
            return httpx.Response(302, headers={"location": urls[1]})
        assert request.url.params["query"] == "private_second"
        if fail:
            raise httpx.ConnectError(str(request.url))
        return httpx.Response(
            200, headers={"content-type": "text/plain"}, stream=httpx.ByteStream(b"public")
        )

    client = httpx.AsyncClient
    monkeypatch.setattr(tools, "resolve", dns)
    monkeypatch.setattr(
        httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(respond), **kw)
    )
    if fail:
        with pytest.raises(RetrievalError, match="^retrieval_failed$"):
            dispatch(call_for(urls[0]), urls, 2)
    else:
        assert dispatch(call_for(urls[0]), urls, 2).text == "public"
    logging.getLogger("httpx").info("unrelated log")
    assert "unrelated log" in caplog.text and "private_" not in caplog.text
