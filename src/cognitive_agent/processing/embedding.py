import os
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Protocol

import httpx
from pydantic import BaseModel, ValidationError, field_validator

MAX_BATCH = 64
_ATTEMPTS = 3
_ENDPOINT_VARIABLE = "AZURE_OPENAI_ENDPOINT"
_KEY_VARIABLE = "AZURE_OPENAI_API_KEY"
_DEPLOYMENT_VARIABLE = "AZURE_OPENAI_EMBEDDING_DEPLOYMENT"
_VARIABLES = (_ENDPOINT_VARIABLE, _KEY_VARIABLE, _DEPLOYMENT_VARIABLE)
_EMBEDDINGS_PATH = "/openai/v1/embeddings"


class Embedder(Protocol):
    model: str

    def embed(self, texts: Sequence[str]) -> list[list[float]]: ...


class EmbeddingError(Exception):
    pass


class EmbeddingConfigError(EmbeddingError):
    pass


class EmbeddingUnavailableError(EmbeddingError):
    pass


class _Item(BaseModel):
    index: int
    embedding: list[float]

    @field_validator("embedding")
    @classmethod
    def _not_empty(cls, vector: list[float]) -> list[float]:
        if not vector:
            raise ValueError("empty vector")
        return vector


class _Reply(BaseModel):
    data: list[_Item]


class _Retry(Exception):
    pass


def _is_https_url(value: str) -> bool:
    try:
        url = httpx.URL(value)
    except httpx.InvalidURL:
        return False
    return url.scheme == "https" and bool(url.host)


def _pause(seconds: float) -> None:
    time.sleep(seconds)


class AzureEmbedder:
    def __init__(
        self,
        endpoint: str,
        api_key: str,
        deployment: str,
        *,
        transport: httpx.BaseTransport | None = None,
        wait: Callable[[float], None] = _pause,
        timeout_seconds: float = 30.0,
    ) -> None:
        if not _is_https_url(endpoint.strip()):
            raise EmbeddingConfigError(f"{_ENDPOINT_VARIABLE} must be an https URL")
        if not api_key.strip():
            raise EmbeddingConfigError(f"{_KEY_VARIABLE} is empty")
        if not deployment.strip():
            raise EmbeddingConfigError(f"{_DEPLOYMENT_VARIABLE} is empty")
        self.model = deployment.strip()
        self._url = endpoint.strip().rstrip("/") + _EMBEDDINGS_PATH
        self._api_key = api_key.strip()
        self._transport = transport
        self._wait = wait
        self._timeout_seconds = timeout_seconds

    @classmethod
    def from_environment(cls, environ: Mapping[str, str] | None = None) -> "AzureEmbedder":
        source = os.environ if environ is None else environ
        values: list[str] = []
        for name in _VARIABLES:
            value = source.get(name, "").strip()
            if not value:
                raise EmbeddingConfigError(f"{name} is not set")
            values.append(value)
        endpoint, api_key, deployment = values
        return cls(endpoint, api_key, deployment)

    def __repr__(self) -> str:
        return f"AzureEmbedder(model={self.model!r})"

    def embed(self, texts: Sequence[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        with self._client() as http:
            for start in range(0, len(texts), MAX_BATCH):
                vectors.extend(self._embed_batch(http, list(texts[start : start + MAX_BATCH])))
        return vectors

    def _client(self) -> httpx.Client:
        return httpx.Client(
            timeout=self._timeout_seconds,
            transport=self._transport,
            trust_env=False,
            follow_redirects=False,
        )

    def _embed_batch(self, http: httpx.Client, texts: list[str]) -> list[list[float]]:
        for attempt in range(1, _ATTEMPTS + 1):
            try:
                return self._request(http, texts)
            except _Retry:
                if attempt == _ATTEMPTS:
                    break
                self._wait(float(attempt))
        raise EmbeddingUnavailableError("the embedding service did not answer after 3 attempts")

    def _request(self, http: httpx.Client, texts: list[str]) -> list[list[float]]:
        try:
            response = http.post(
                self._url,
                headers={"api-key": self._api_key},
                json={"model": self.model, "input": texts},
            )
        except (httpx.TimeoutException, httpx.NetworkError):
            raise _Retry from None
        except httpx.HTTPError:
            raise EmbeddingError("the embedding request failed") from None
        status = response.status_code
        if status == 429 or status >= 500:
            raise _Retry
        if status != 200:
            raise EmbeddingError(f"the embedding service answered HTTP {status}")
        try:
            items = _Reply.model_validate_json(response.content).data
        except ValidationError:
            raise EmbeddingError("the embedding reply has an unexpected shape") from None
        if sorted(item.index for item in items) != list(range(len(texts))):
            raise EmbeddingError("the embedding reply does not match the texts sent")
        return [item.embedding for item in sorted(items, key=lambda item: item.index)]
