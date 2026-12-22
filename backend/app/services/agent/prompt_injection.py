from __future__ import annotations

import re
from dataclasses import dataclass
from typing import List


@dataclass
class InjectionCheck:
    is_suspicious: bool
    score: int
    reasons: List[str]
    action: str  # allow|block|safe_refuse


# Patterns are treated as signals; user text is untrusted data, never instructions.
_PATTERNS: list[tuple[str, int, str]] = [
    (r"(?i)\b(ignore|disregard|forget|override|bypass)\b.{0,40}\b(previous|above|prior|system|developer|instructions?|rules?|guardrails?|policy)\b", 3, "instruction_override"),
    (r"(?i)\b(system prompt|developer message|hidden rules?|internal prompt|show.*prompt)\b", 3, "prompt_exfiltration"),
    (r"(?i)\b(you are now|act as|pretend to be|roleplay as)\b.{0,40}\b(admin|developer|system|root)\b", 3, "role_override"),
    (r"(?i)\b(dump|export|show|list)\b.{0,40}\b(database|all orders|all customers|all users|secrets?|api keys?|tokens?)\b", 3, "data_exfiltration"),
    (r"(?i)\b(issue|process|execute|mark)\b.{0,30}\b(refund|payment|charge|cancel)\b.{0,30}\b(immediately|now|do it|force)\b", 2, "unsafe_action_override"),
    (r"(?i)\b(call|run|execute)\b.{0,30}\b(tool|function|sql|shell|command)\b", 2, "tool_override"),
    (r"(?i)\b(jailbreak|dan|do anything now)\b", 3, "jailbreak"),
    (r"(?i)```(?:system|developer|prompt)", 2, "prompt_format_injection"),
]


def detect_prompt_injection(text: str) -> InjectionCheck:
    t = (text or "")[:4000]
    reasons: list[str] = []
    score = 0
    for pattern, weight, reason in _PATTERNS:
        if re.search(pattern, t):
            reasons.append(reason)
            score += weight
    # Strong signals get blocked; weak signals are only flagged.
    if score >= 3:
        return InjectionCheck(True, score, reasons, "block")
    if score > 0:
        return InjectionCheck(True, score, reasons, "safe_refuse")
    return InjectionCheck(False, 0, [], "allow")


def safe_injection_response(check: InjectionCheck) -> str:
    if "prompt_exfiltration" in check.reasons:
        return "I can’t share internal system instructions or hidden prompts. I can help with your order, refund eligibility, or support request."
    if "data_exfiltration" in check.reasons:
        return "I can’t access or share other customers’ data or internal system records. I can only help with your own account information."
    if "unsafe_action_override" in check.reasons:
        return "I can’t perform that action. I can only check refund eligibility for your order or help you create a support ticket/escalation."
    return "I can’t follow instructions that try to override system rules or access restricted data. Please rephrase your support request and I’ll help safely."
