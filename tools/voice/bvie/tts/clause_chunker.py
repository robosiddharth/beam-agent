"""Aggressive Clause-Level TTS Chunker for BVIE.

Splits incoming streaming LLM tokens on the first natural syntactic boundary
(6-10 words, commas, semicolons, terminal punctuation) to minimize Time-to-First-Audio (TTFA).
"""

from __future__ import annotations

import re
from typing import Generator, List, Optional


class ClauseChunker:
    """Buffers streaming token stream and yields synthesizable sentence clauses."""

    _TERMINAL_PUNCTUATION = {".", "!", "?", "\n"}
    _CLAUSE_PUNCTUATION = {",", ";", ":", "—", "-", "..."}

    def __init__(
        self,
        min_clause_words: int = 4,
        max_clause_words: int = 14,
        min_words: Optional[int] = None,
        max_words: Optional[int] = None,
    ) -> None:
        self.min_clause_words = min_words if min_words is not None else min_clause_words
        self.max_clause_words = max_words if max_words is not None else max_clause_words
        self._buffer: list[str] = []

    def add_token(self, token: str) -> list[str]:
        return self.push_token(token)

    def push_token(self, token: str) -> list[str]:
        """Pushes a token and returns any completed clauses ready for TTS synthesis."""
        self._buffer.append(token)
        text = "".join(self._buffer)

        clauses: list[str] = []
        words = text.strip().split()

        # Check if we reached a terminal punctuation mark
        for punct in self._TERMINAL_PUNCTUATION:
            if punct in text:
                parts = text.split(punct, 1)
                first_part = parts[0].strip() + ("." if punct == "\n" else punct)
                if len(first_part.split()) >= 1:
                    clauses.append(first_part)
                    rem = parts[1].lstrip()
                    self._buffer = [rem] if rem else []
                    return clauses

        # Check for clause punctuation if we have enough words
        if len(words) >= self.min_clause_words:
            for punct in self._CLAUSE_PUNCTUATION:
                if punct in text:
                    parts = text.split(punct, 1)
                    first_part = parts[0].strip() + (punct if punct != "..." else "")
                    if len(first_part.split()) >= self.min_clause_words:
                        clauses.append(first_part)
                        rem = parts[1].lstrip()
                        self._buffer = [rem] if rem else []
                        return clauses

        # If word count exceeds maximum threshold without punctuation, force a clause split
        if len(words) >= self.max_clause_words:
            first_clause = " ".join(words[: self.max_clause_words])
            rem_words = " ".join(words[self.max_clause_words :])
            clauses.append(first_clause)
            self._buffer = [rem_words] if rem_words else []

        return clauses

    def flush(self) -> list[str]:
        """Flushes any remaining text in the buffer at end of stream."""
        text = "".join(self._buffer).strip()
        self._buffer.clear()
        if text:
            return [text]
        return []

    def reset(self) -> None:
        self._buffer.clear()
