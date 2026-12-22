"""Scoped Chroma v2 index. Only authoritative rows supply text to agents."""

import asyncio
import math
import re
from hashlib import sha256
from typing import Any, Literal, Protocol
from uuid import UUID

import httpx
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.contracts import Evidence, Limits
from app.store import Chunk, Run, Source, Store, WorkflowFailure


def digest(text: str) -> str:
    return sha256(text.encode()).hexdigest()


# Stable IDs allocate 100 positions per source (at most 63 chunks at minimum width).
SOURCE_STRIDE = 100


def records(store: Store, run: Run) -> dict[str, Evidence]:
    if run.workspace != store.workspace:
        raise WorkflowFailure("workspace_mismatch")
    with store.sessions() as session:
        pairs = session.execute(
            select(Chunk, Source)
            .join(Source, Source.id == Chunk.source_id)
            .where(
                Source.workspace == run.workspace,
                Chunk.run_id == run.id,
                Source.run_id == run.id,
                Source.original_url.in_(run.sources),
                Source.final_url.in_(run.sources),
            )
        )
        width = Limits.model_validate(run.limits).chunk_size
        result = {}
        for row, src in pairs:
            # Check the actual occurrence, even when the same phrase appears elsewhere.
            offset = ((int(row.id[1:]) - 1) % SOURCE_STRIDE) * width
            raw = src.content[offset : offset + width]
            if raw.strip() != row.excerpt or digest(row.excerpt) != row.digest:
                continue
            start = offset + len(raw) - len(raw.lstrip())
            end = start + len(row.excerpt)
            result[row.id] = Evidence(
                id=row.id,
                title="Source " + row.id,
                source=src.final_url,
                excerpt=row.excerpt,
                partial_start=start > 0
                and not (
                    src.content[start - 1].isspace()
                    and src.content[:start].rstrip().endswith((".", "!", "?"))
                ),
                partial_end=not row.excerpt.endswith((".", "!", "?"))
                or (end < len(src.content) and not src.content[end].isspace()),
            )
        return result


class MemorySettings(BaseModel):
    host: Literal["127.0.0.1", "chroma"] = "127.0.0.1"
    port: int = Field(default=8001, ge=1, le=65535)
    workspace: str = Field(default="local", pattern=r"^[a-zA-Z0-9_-]{1,64}$")
    model: str = Field(default="fixture", pattern=r"^[\w.:-]{1,80}$")
    dimensions: int = Field(default=384, ge=32, le=1024)


class Encoder(Protocol):
    async def encode(self, client: httpx.AsyncClient, texts: list[str]) -> list[list[float]]: ...


class LocalEncoder:
    def __init__(self, settings: MemorySettings):
        self.settings = settings

    async def encode(self, client: httpx.AsyncClient, texts: list[str]) -> list[list[float]]:
        size = self.settings.dimensions
        vectors: list[list[float]] = []
        if self.settings.model == "fixture":
            for text in texts:
                values = [0.0] * size
                for word in set(re.findall(r"\w+", text.casefold()) or ["empty"]):
                    values[int(digest(word)[:8], 16) % size] += 1
                vectors.append(values)
        else:
            response = await client.post(
                "http://127.0.0.1:11434/api/embed",
                json={"model": self.settings.model, "input": texts, "truncate": False},
            )
            response.raise_for_status()
            vectors = response.json()["embeddings"]
        if len(vectors) != len(texts):
            raise ValueError
        result = []
        for vector in vectors:
            norm = math.hypot(*vector)
            if len(vector) != size or not math.isfinite(norm) or not norm:
                raise ValueError
            result.append([x / norm for x in vector])
        return result


class Memory:
    def __init__(self, settings: MemorySettings, encoder: Encoder | None = None):
        self.settings = settings
        self.encoder = encoder or LocalEncoder(settings)
        self.base = (
            f"http://{settings.host}:{settings.port}/api/v2/tenants/"
            "default_tenant/databases/default_database/collections"
        )
        self.name = "agentflow-" + digest(f"v1:{settings.model}:{settings.dimensions}")[:20]

    async def sync(
        self,
        run: Run,
        rows: dict[str, Evidence],
        top_k: int,
        rebuild: bool,
        report: str | None,
        timeout: float,
    ) -> list[Evidence]:
        if run.workspace != self.settings.workspace or not 0 <= top_k <= 5:
            raise WorkflowFailure("invalid_memory_scope")
        async with (
            asyncio.timeout(timeout),
            httpx.AsyncClient(trust_env=False, timeout=10) as client,
        ):

            async def post(path: str, **data: Any) -> Any:
                response = await client.post(self.base + path, json=data)
                response.raise_for_status()
                return response.json() if response.content else None

            collection = await post("", name=self.name, get_or_create=True)
            path = "/" + str(UUID(collection["id"]))
            scope = {"run": run.id, "workspace": run.workspace}
            where = {"$and": [{key: {"$eq": value}} for key, value in scope.items()]}
            if rebuild:
                await post(path + "/delete", where=where)
            items = {
                digest(run.workspace + ":" + run.id + ":" + key + ":" + row.excerpt): row
                for key, row in rows.items()
            }
            metadata = {
                key: {**scope, "kind": "evidence", "ref": row.id} for key, row in items.items()
            }
            texts = {key: row.excerpt for key, row in items.items()}
            if report:
                for i in range(0, len(report), 500):
                    key = digest(run.workspace + run.id + "report" + str(i))
                    metadata[key] = {**scope, "kind": "report", "ref": str(i)}
                    texts[key] = report[i : i + 500]
            existing = await post(path + "/get", where=where, include=[])
            missing = sorted(set(texts) - set(existing["ids"]))
            for start in range(0, len(missing), 32):
                batch = missing[start : start + 32]
                vectors = await self.encoder.encode(client, [texts[k] for k in batch])
                await post(
                    path + "/upsert",
                    ids=batch,
                    metadatas=[metadata[k] for k in batch],
                    embeddings=vectors,
                )
            if not items or rebuild or top_k == 0:
                return []
            where["$and"].append({"kind": {"$eq": "evidence"}})
            query = await self.encoder.encode(client, [run.objective[:500]])
            matches = await post(
                path + "/query",
                query_embeddings=query,
                where=where,
                n_results=min(top_k, len(items)),
                include=["distances"],
            )
            return [items[k] for k in dict.fromkeys(matches["ids"][0]) if k in items][:top_k]

    def search(
        self, store: Store, run: Run, top_k: int, timeout: float = 30, *, rebuild: bool = False
    ) -> list[Evidence]:
        rows = records(store, run)
        try:
            return asyncio.run(self.sync(run, rows, top_k, rebuild, run.report, timeout))
        except (
            httpx.HTTPError,
            TimeoutError,
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            ArithmeticError,
            RecursionError,
        ) as exc:
            raise WorkflowFailure("memory_unavailable") from exc
