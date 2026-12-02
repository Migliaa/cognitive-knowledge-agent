import json
import traceback
from collections.abc import Callable

import httpx
import pytest

from cognitive_agent.processing.embedding import (
    AzureEmbedder,
    EmbeddingConfigError,
    EmbeddingError,
    EmbeddingUnavailableError,
)

pytestmark = pytest.mark.usefixtures("refuse_network")

ENDPOINT = "https://example.openai.azure.com"
KEY = "key-" + "-".join(["zz", "secret"])
DEPLOYMENT = "embedding-deployment"
MARKER = "-".join(["zz", "private", "content"])

Handler = Callable[[httpx.Request], httpx.Response]


def vectors_for(request: httpx.Request) -> list[list[float]]:
    return [[float(len(text)), 1.0] for text in json.loads(request.content)["input"]]


def reply(request: httpx.Request, reverse: bool = False) -> httpx.Response:
    vectors = vectors_for(request)
    data = [{"index": index, "embedding": vector} for index, vector in enumerate(vectors)]
    return httpx.Response(200, json={"data": data[::-1] if reverse else data})


def make_embedder(handler: Handler, waits: list[float] | None = None) -> AzureEmbedder:
    return AzureEmbedder(
        ENDPOINT + "/",
        KEY,
        DEPLOYMENT,
        transport=httpx.MockTransport(handler),
        wait=(waits if waits is not None else []).append,
    )


def failing_then(failures: list[object], requests: list[httpx.Request]) -> Handler:
    outcomes = iter(failures)

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        outcome = next(outcomes, None)
        if isinstance(outcome, Exception):
            raise outcome
        if isinstance(outcome, int):
            return httpx.Response(outcome, text=f"{MARKER} {KEY}")
        return reply(request)

    return handler


def test_request_shape() -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return reply(request, reverse=True)

    vectors = make_embedder(handler).embed(["a", "bb", "ccc"])

    assert vectors == [[1.0, 1.0], [2.0, 1.0], [3.0, 1.0]]
    (request,) = requests
    assert request.method == "POST"
    assert str(request.url) == ENDPOINT + "/openai/v1/embeddings"
    assert request.headers["api-key"] == KEY
    assert json.loads(request.content) == {"model": DEPLOYMENT, "input": ["a", "bb", "ccc"]}


def test_batches_of_64() -> None:
    sizes: list[int] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sizes.append(len(json.loads(request.content)["input"]))
        return reply(request)

    texts = ["x" * number for number in range(130)]

    vectors = make_embedder(handler).embed(texts)

    assert sizes == [64, 64, 2]
    assert [vector[0] for vector in vectors] == [float(number) for number in range(130)]


@pytest.mark.parametrize("missing", ["endpoint", "key", "deployment"])
@pytest.mark.parametrize("empty", [False, True])
def test_config_errors_name_the_variable(missing: str, empty: bool) -> None:
    names = {
        "endpoint": "AZURE_OPENAI_ENDPOINT",
        "key": "AZURE_OPENAI_API_KEY",
        "deployment": "AZURE_OPENAI_EMBEDDING_DEPLOYMENT",
    }
    environ = {
        names["endpoint"]: ENDPOINT,
        names["key"]: KEY,
        names["deployment"]: DEPLOYMENT,
    }
    if empty:
        environ[names[missing]] = "  "
    else:
        del environ[names[missing]]

    with pytest.raises(EmbeddingConfigError) as raised:
        AzureEmbedder.from_environment(environ)

    assert names[missing] in str(raised.value)
    assert KEY not in str(raised.value)


def test_insecure_endpoint_is_refused_without_quoting_it() -> None:
    environ = {
        "AZURE_OPENAI_ENDPOINT": "http://" + MARKER + ".example.com",
        "AZURE_OPENAI_API_KEY": KEY,
        "AZURE_OPENAI_EMBEDDING_DEPLOYMENT": DEPLOYMENT,
    }

    with pytest.raises(EmbeddingConfigError) as raised:
        AzureEmbedder.from_environment(environ)

    assert "AZURE_OPENAI_ENDPOINT" in str(raised.value)
    assert MARKER not in str(raised.value)


def test_proxies_and_redirects_are_not_used(monkeypatch: pytest.MonkeyPatch) -> None:
    for name in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY"):
        monkeypatch.setenv(name, "http://proxy.invalid:8080")
    requests: list[httpx.Request] = []

    def redirect(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return httpx.Response(302, headers={"Location": "https://elsewhere.example.com/"})

    embedder = make_embedder(redirect)

    with embedder._client() as http:
        assert http.trust_env is False
    with pytest.raises(EmbeddingError):
        embedder.embed(["text"])
    assert len(requests) == 1


def transient_failures() -> list[Callable[[], object]]:
    return [
        lambda: 429,
        lambda: 500,
        lambda: 503,
        lambda: httpx.ReadTimeout("slow"),
        lambda: httpx.ConnectError("refused"),
    ]


@pytest.mark.parametrize("failure", transient_failures())
@pytest.mark.parametrize("failed_attempts", [1, 2])
def test_transient_errors_are_retried(failure: Callable[[], object], failed_attempts: int) -> None:
    requests: list[httpx.Request] = []
    waits: list[float] = []
    handler = failing_then([failure() for _ in range(failed_attempts)], requests)

    vectors = make_embedder(handler, waits).embed(["text"])

    assert vectors == [[4.0, 1.0]]
    assert len(requests) == failed_attempts + 1
    assert waits == [1.0, 2.0][:failed_attempts]


@pytest.mark.parametrize("failure", transient_failures())
def test_retries_are_bounded(failure: Callable[[], object]) -> None:
    requests: list[httpx.Request] = []
    waits: list[float] = []
    handler = failing_then([failure() for _ in range(5)], requests)

    with pytest.raises(EmbeddingUnavailableError):
        make_embedder(handler, waits).embed(["text"])

    assert len(requests) == 3
    assert waits == [1.0, 2.0]


def wrong_shapes() -> list[httpx.Response]:
    return [
        httpx.Response(200, text="not json"),
        httpx.Response(200, json={"data": "text"}),
        httpx.Response(200, json={"data": [{"index": 0, "embedding": ["a"]}]}),
        httpx.Response(200, json={"data": [{"index": 0, "embedding": []}]}),
        httpx.Response(200, json={"data": [{"index": 0, "embedding": [1.0]}]}),
        httpx.Response(200, json={"data": [{"index": 5, "embedding": [1.0]}] * 2}),
        httpx.Response(200, json={"data": []}),
        httpx.Response(200, text="[" * 5000),
    ]


@pytest.mark.parametrize(
    "response", [httpx.Response(status) for status in (400, 401, 404)] + wrong_shapes()
)
def test_other_errors_are_not_retried(response: httpx.Response) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        return response

    with pytest.raises(EmbeddingError) as raised:
        make_embedder(handler).embed(["first", "second"])

    assert not isinstance(raised.value, EmbeddingUnavailableError)
    assert len(requests) == 1


@pytest.mark.parametrize(
    "failure", [httpx.RemoteProtocolError("closed"), httpx.DecodingError("bad gzip")]
)
def test_protocol_and_decoding_errors_are_not_retried(failure: Exception) -> None:
    requests: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests.append(request)
        raise failure

    with pytest.raises(EmbeddingError) as raised:
        make_embedder(handler).embed(["text"])

    assert not isinstance(raised.value, EmbeddingUnavailableError)
    assert len(requests) == 1


def test_errors_do_not_quote_text_or_key() -> None:
    texts = [MARKER, "other"]
    failures: list[list[object]] = [[400], [503] * 3, [httpx.ConnectError(MARKER)] * 3]
    for failure in failures:
        with pytest.raises(EmbeddingError) as raised:
            make_embedder(failing_then(failure, [])).embed(texts)
        shown = "".join(traceback.format_exception(raised.value)) + repr(raised.value)
        assert MARKER not in shown and KEY not in shown

    embedder = make_embedder(lambda request: reply(request))
    assert KEY not in repr(embedder) and KEY not in str(embedder)
