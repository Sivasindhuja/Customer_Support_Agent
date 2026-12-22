from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

import httpx

from app.core.config import get_settings


@dataclass
class VectorHit:
    chunk_id: str
    score: float
    metadata: Dict[str, Any]


class WeaviateVectorIndex:
    def __init__(self, url: Optional[str] = None, api_key: Optional[str] = None, collection_name: Optional[str] = None):
        settings = get_settings()
        self.url = (url or settings.weaviate_url).rstrip("/")
        self.api_key = api_key or settings.weaviate_api_key
        self.collection_name = collection_name or settings.weaviate_collection
        self._timeout = 30.0

    def _headers(self) -> Dict[str, str]:
        h = {"Content-Type": "application/json"}
        if self.api_key:
            h["Authorization"] = f"Bearer {self.api_key}"
            h["X-Weaviate-Api-Key"] = self.api_key
        return h

    def _request(self, method: str, path: str, **kwargs):
        if not self.url:
            raise RuntimeError("WEAVIATE_URL is not configured")
        resp = httpx.request(method, self.url + path, headers=self._headers(), timeout=self._timeout, **kwargs)
        if resp.status_code >= 400:
            raise RuntimeError(f"Weaviate {resp.status_code}: {resp.text[:500]}")
        return resp

    def _ensure_schema(self) -> None:
        # check class exists
        r = httpx.get(self.url + "/v1/schema/" + self.collection_name, headers=self._headers(), timeout=self._timeout)
        if r.status_code == 200:
            return
        payload = {
            "class": self.collection_name,
            "vectorizer": "none",
            "properties": [
                {"name": "chunk_id", "dataType": ["text"]},
                {"name": "document_id", "dataType": ["text"]},
                {"name": "chunk_index", "dataType": ["int"]},
                {"name": "title", "dataType": ["text"]},
                {"name": "source_type", "dataType": ["text"]},
                {"name": "status", "dataType": ["text"]},
                {"name": "is_approved", "dataType": ["boolean"]},
                {"name": "text", "dataType": ["text"]},
            ],
        }
        self._request("POST", "/v1/schema", json=payload)

    def is_available(self) -> bool:
        try:
            self._ensure_schema()
            return True
        except Exception:
            return False

    def reset(self) -> None:
        # delete class and recreate (scoped to this collection only)
        try:
            self._request("DELETE", f"/v1/schema/{self.collection_name}")
        except Exception:
            pass
        self._ensure_schema()

    def upsert_chunks(self, ids: List[str], embeddings: List[List[float]], documents: List[str], metadatas: List[Dict[str, Any]]) -> None:
        if not ids:
            return
        self._ensure_schema()
        # Weaviate batch objects
        objects = []
        for cid, emb, doc_text, meta in zip(ids, embeddings, documents, metadatas):
            props = {
                "chunk_id": cid,
                "document_id": meta.get("document_id"),
                "chunk_index": int(meta.get("chunk_index") or 0),
                "title": meta.get("title"),
                "source_type": meta.get("source_type"),
                "status": meta.get("status"),
                "is_approved": bool(meta.get("is_approved")),
                "text": doc_text,
            }
            # deterministic UUID from chunk id
            import uuid
            obj_id = str(uuid.uuid5(uuid.NAMESPACE_URL, f"customer-support:{self.collection_name}:{cid}"))
            objects.append({"class": self.collection_name, "id": obj_id, "properties": props, "vector": emb})
        # batch in chunks
        for i in range(0, len(objects), 50):
            batch = objects[i:i+50]
            self._request("POST", "/v1/batch/objects", json={"objects": batch})

    def delete_by_document_id(self, document_id: str) -> None:
        try:
            self._request("DELETE", f"/v1/batch/objects?match[class]={self.collection_name}&match[where][path]=document_id&match[where][operator]=Equal&match[where][valueText]={document_id}")
        except Exception:
            pass

    def delete_ids(self, ids: List[str]) -> None:
        # not needed in current flow; ignore
        return

    def query(self, query_embedding: List[float], top_k: int, where: Optional[Dict[str, Any]] = None) -> List[VectorHit]:
        if top_k <= 0:
            return []
        self._ensure_schema()
        where_clause = ""
        if where and "is_approved" in where:
            val = str(bool(where["is_approved"])).lower()
            where_clause = f', where: {{path: ["is_approved"], operator: Equal, valueBoolean: {val}}}'
        # GraphQL nearVector
        gql = {
            "query": f"""{{
  Get {{
    {self.collection_name}(nearVector: {{vector: {query_embedding}}}, limit: {int(top_k)}{where_clause}) {{
      chunk_id document_id chunk_index title source_type status is_approved text
      _additional {{ distance certainty }}
    }}
  }}
}}"""
        }
        resp = self._request("POST", "/v1/graphql", json=gql)
        data = resp.json()
        items = (((data.get("data") or {}).get("Get") or {}).get(self.collection_name) or [])
        hits: List[VectorHit] = []
        for it in items:
            add = it.get("_additional") or {}
            # certainty is similarity-ish; distance smaller is better
            score = add.get("certainty")
            if score is None:
                dist = add.get("distance")
                try:
                    score = 1.0 - float(dist)
                except Exception:
                    score = 0.0
            meta = {k: it.get(k) for k in ["document_id", "chunk_index", "title", "source_type", "status", "is_approved"]}
            hits.append(VectorHit(chunk_id=str(it.get("chunk_id")), score=float(score), metadata=meta))
        return hits

    def count(self) -> int:
        # lightweight approximation; not critical
        try:
            gql = {"query": f"{{ Aggregate {{ {self.collection_name} {{ meta {{ count }} }} }} }}"}
            resp = self._request("POST", "/v1/graphql", json=gql)
            data = resp.json()
            agg = (((data.get("data") or {}).get("Aggregate") or {}).get(self.collection_name) or [])
            if agg:
                return int(((agg[0].get("meta") or {}).get("count")) or 0)
        except Exception:
            pass
        return 0
