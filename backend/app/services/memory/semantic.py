from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Optional

from sqlalchemy.orm import Session

from .repository import MemoryRepository
from .types import MemoryCreate, MemoryQuery, MemoryStatus, MemoryType

# Allowlisted semantic memory keys. Anything not mapped here is rejected.
_ALLOWED_KEYS = {
    "pref:contact_method",
    "pref:language",
}

# Sensitive / unsafe content must never be stored as semantic memory.
_SENSITIVE_PATTERNS = [
    r"\b\d{13,19}\b",  # card-like numbers
    r"\b\d{3}-\d{2}-\d{4}\b",  # SSN-like
    r"\b(password|passwd|cvv|cvc|pin|otp|one[- ]time|secret|api[_ -]?key|token)\b",
    r"\b(card number|credit card|debit card|bank account|routing number)\b",
]

_CONTACT_PATTERNS = [
    (re.compile(r"\b(prefer|preferred|rather|please)\b.*\b(email|e-mail)\b", re.I), "email"),
    (re.compile(r"\b(email|e-mail)\b.*\b(prefer|preferred|rather|please)\b", re.I), "email"),
    (re.compile(r"\b(prefer|preferred|rather|please)\b.*\b(phone|call|sms|text)\b", re.I), "phone"),
    (re.compile(r"\b(phone|call|sms|text)\b.*\b(prefer|preferred|rather|please)\b", re.I), "phone"),
]

_LANGUAGE_PATTERN = re.compile(r"\b(prefer|preferred)\b.*\b(english|spanish|french|german|hindi|arabic|chinese)\b", re.I)


@dataclass
class SemanticCandidate:
    memory_key: str
    content: str
    confidence: float
    source_type: str
    source_id: Optional[str]
    source_ref: dict


class SemanticMemoryService:
    """Deterministic, rule-based semantic memory extraction/validation (M5-A4).

    Safety: allowlisted keys only, sensitive-data rejection, provenance required,
    customer-scoped DB retrieval/writes, no LLM extraction.
    """

    def __init__(self, db: Session):
        self.db = db
        self.repo = MemoryRepository(db)

    def _contains_sensitive(self, text: str) -> bool:
        t = text or ""
        return any(re.search(p, t, re.I) for p in _SENSITIVE_PATTERNS)

    def extract_candidates(self, *, message_text: str, conversation_id: Optional[str], message_id: Optional[str]) -> list[SemanticCandidate]:
        text = (message_text or "").strip()
        if not text or len(text) > 500:
            return []
        if self._contains_sensitive(text):
            return []

        out: list[SemanticCandidate] = []
        for pattern, value in _CONTACT_PATTERNS:
            if pattern.search(text):
                out.append(SemanticCandidate(
                    memory_key="pref:contact_method",
                    content=f"Customer prefers contact method: {value}.",
                    confidence=0.9,
                    source_type="conversation_message",
                    source_id=message_id,
                    source_ref={"conversation_id": conversation_id, "message_id": message_id, "value": value},
                ))
                break

        m = _LANGUAGE_PATTERN.search(text)
        if m:
            lang = m.group(2).lower()
            out.append(SemanticCandidate(
                memory_key="pref:language",
                content=f"Customer prefers language: {lang}.",
                confidence=0.9,
                source_type="conversation_message",
                source_id=message_id,
                source_ref={"conversation_id": conversation_id, "message_id": message_id, "value": lang},
            ))

        # allowlist enforcement
        return [c for c in out if c.memory_key in _ALLOWED_KEYS]

    def validate_candidate(self, candidate: SemanticCandidate) -> tuple[bool, str]:
        if candidate.memory_key not in _ALLOWED_KEYS:
            return False, "key_not_allowlisted"
        if not candidate.content or len(candidate.content) > 300:
            return False, "invalid_content"
        if self._contains_sensitive(candidate.content):
            return False, "sensitive_content"
        if candidate.confidence is None or candidate.confidence < 0.7:
            return False, "low_confidence"
        if not candidate.source_type:
            return False, "missing_provenance"
        return True, "ok"

    def upsert_candidate(self, *, customer_id: str, conversation_id: Optional[str], candidate: SemanticCandidate) -> Optional[object]:
        ok, _reason = self.validate_candidate(candidate)
        if not ok:
            return None
        # conflict handling: one active semantic record per (customer, key)
        existing = self.repo.list(MemoryQuery(customer_id=customer_id, memory_type=MemoryType.SEMANTIC, memory_key=candidate.memory_key, status=MemoryStatus.ACTIVE, include_expired=False))
        if existing:
            rec = existing[0]
            return self.repo.update_fields(
                rec.id,
                customer_id,
                content=candidate.content,
                confidence=candidate.confidence,
                source_type=candidate.source_type,
                source_id=candidate.source_id,
                source_ref_json=json.dumps(candidate.source_ref, sort_keys=True),
                conversation_id=conversation_id,
                status=MemoryStatus.ACTIVE.value,
            )
        return self.repo.create(MemoryCreate(
            customer_id=customer_id,
            memory_type=MemoryType.SEMANTIC,
            memory_key=candidate.memory_key,
            content=candidate.content,
            status=MemoryStatus.ACTIVE,
            confidence=candidate.confidence,
            importance=2,
            source_type=candidate.source_type,
            source_id=candidate.source_id,
            source_ref_json=json.dumps(candidate.source_ref, sort_keys=True),
            conversation_id=conversation_id,
            actor_type="system",
        ))

    def extract_and_store(self, *, customer_id: str, conversation_id: Optional[str], message_id: Optional[str], message_text: str) -> list[object]:
        stored = []
        for cand in self.extract_candidates(message_text=message_text, conversation_id=conversation_id, message_id=message_id):
            rec = self.upsert_candidate(customer_id=customer_id, conversation_id=conversation_id, candidate=cand)
            if rec:
                stored.append(rec)
        return stored

    def list_active_semantic(self, *, customer_id: str, limit: int = 10):
        return self.repo.list_active_for_retrieval(customer_id, memory_type=MemoryType.SEMANTIC, limit=limit)
