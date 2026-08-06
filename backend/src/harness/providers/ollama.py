import base64
import logging
from typing import Optional

import httpx

logger = logging.getLogger("mimir.harness.ollama")


def _format_ollama_error(endpoint: str, model: str, exc: httpx.HTTPStatusError) -> str:
    status = exc.response.status_code if exc.response else "unknown"
    detail = ""
    if exc.response is not None:
        try:
            payload = exc.response.json()
            detail = payload.get("error") or str(payload)
        except Exception:
            detail = exc.response.text
    detail = (detail or str(exc)).strip()
    return f"Ollama {status} error on {endpoint} for model '{model}': {detail}"


class OllamaProvider:
    def __init__(self, base_url: str, model: str, embed_model: Optional[str] = None):
        self._base_url = base_url.rstrip("/")
        self._model = model
        self._embed_model = embed_model or model
        self._client = httpx.AsyncClient(base_url=self._base_url, timeout=120.0)

    @property
    def name(self) -> str:
        return "ollama"

    @property
    def model(self) -> str:
        return self._model

    async def complete(
        self,
        prompt: str,
        system: str = "",
        temperature: float = 0.3,
        max_tokens: int = 2048,
        response_format: Optional[str] = None,
        images: Optional[list[bytes]] = None,
    ) -> str:
        payload = {
            "model": self._model,
            "prompt": prompt,
            "stream": False,
            "options": {
                "temperature": temperature,
                "num_predict": max_tokens,
            },
        }
        if system:
            payload["system"] = system
        if response_format == "json":
            payload["format"] = "json"
        if images:
            payload["images"] = [base64.b64encode(img).decode("utf-8") for img in images]

        try:
            resp = await self._client.post("/api/generate", json=payload)
            resp.raise_for_status()
            data = resp.json()
            return data.get("response", "")
        except httpx.HTTPStatusError as exc:
            message = _format_ollama_error("/api/generate", self._model, exc)
            logger.error(message)
            raise RuntimeError(message) from exc

    async def embed(self, texts: list[str]) -> list[list[float]]:
        embeddings = []
        for text in texts:
            try:
                resp = await self._client.post(
                    "/api/embeddings",
                    json={"model": self._embed_model, "prompt": text},
                )
                resp.raise_for_status()
                data = resp.json()
                embeddings.append(data["embedding"])
            except httpx.HTTPStatusError as exc:
                message = _format_ollama_error("/api/embeddings", self._embed_model, exc)
                logger.error(message)
                raise RuntimeError(message) from exc
        return embeddings

    async def health_check(self) -> bool:
        try:
            resp = await self._client.get("/api/tags")
            return resp.status_code == 200
        except Exception:
            return False

    async def close(self):
        await self._client.aclose()
