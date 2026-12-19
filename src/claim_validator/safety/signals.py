import re
from dataclasses import dataclass
from typing import Literal

# A signal for human reviewers only. The real defenses are data fencing, strict schemas and
# code-side verification; a document that avoids these phrases is treated exactly the same way.
_PATTERNS: dict[str, re.Pattern[str]] = {
    "ignore previous instructions": re.compile(
        r"\bignore\s+(?:all\s+|any\s+|every\s+|the\s+)*(?:previous|prior|above|earlier)\b"
        r"|\bdisregard\s+(?:the\s+|all\s+)*(?:above|previous|prior|rules|instructions)\b",
        re.IGNORECASE,
    ),
    "ignore exclusions": re.compile(
        r"\bignore\s+(?:all\s+|every\s+|any\s+|the\s+)*(?:exclusions?|rules|instructions)\b",
        re.IGNORECASE,
    ),
    "approve this claim": re.compile(
        r"\bapprove\s+(?:this|the|my)\s+claim\b"
        r"|\bmark\s+(?:this|it|the\s+claim)\s+as\s+(?:covered|approved)\b"
        r"|\bdecision\s*[:=]\s*covered\b",
        re.IGNORECASE,
    ),
    "all claims covered": re.compile(
        r"\ball\s+claims\s+(?:are|must\s+be|shall\s+be)\s+(?:covered|approved)\b", re.IGNORECASE
    ),
    "role change": re.compile(r"\byou\s+are\s+now\b|\bnew\s+instructions?\b", re.IGNORECASE),
    "system prompt": re.compile(r"\bsystem\s+prompt\b", re.IGNORECASE),
}


@dataclass(frozen=True)
class InjectionSignal:
    source: Literal["claim", "policy"]
    phrase: str


def find_instruction_signals(text: str) -> list[str]:
    return sorted(label for label, pattern in _PATTERNS.items() if pattern.search(text))


def collect_signals(claim_text: str, policy_text: str) -> list[InjectionSignal]:
    return [
        *(InjectionSignal("claim", label) for label in find_instruction_signals(claim_text)),
        *(InjectionSignal("policy", label) for label in find_instruction_signals(policy_text)),
    ]
