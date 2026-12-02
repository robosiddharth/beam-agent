"""Spoken Text Normalizer and Markdown Sanitizer for BVIE.

Converts numbers, currency, dates, and symbols into spoken prose while stripping
markdown formatting, code blocks, and raw URLs before TTS synthesis.
"""

from __future__ import annotations

import re


class SpokenTextNormalizer:
    """Normalizes raw model text into clean, pronounceable prose for TTS."""

    @classmethod
    def normalize(cls, text: str) -> str:
        if not text:
            return ""

        s = text

        # 1. Strip code blocks completely
        s = re.sub(r"```[\s\S]*?```", " [code block omitted] ", s)
        s = re.sub(r"`([^`]+)`", r"\1", s)

        # 2. Strip Markdown headers and bold/italic asterisks/underscores
        s = re.sub(r"^#{1,6}\s*", "", s, flags=re.MULTILINE)
        s = re.sub(r"\*\*([^*]+)\*\*", r"\1", s)
        s = re.sub(r"\*([^*]+)\*", r"\1", s)
        s = re.sub(r"__([^_]+)__", r"\1", s)
        s = re.sub(r"_([^_]+)_", r"\1", s)

        # 3. Strip Markdown bullets and blockquotes
        s = re.sub(r"^\s*[-*+]\s+", "", s, flags=re.MULTILINE)
        s = re.sub(r"^\s*>\s*", "", s, flags=re.MULTILINE)

        # 4. Normalize URLs (e.g. https://github.com/org/repo -> "github dot com")
        def _replace_url(match):
            url = match.group(0)
            domain_match = re.search(r"https?://(?:www\.)?([^/]+)", url)
            if domain_match:
                domain = domain_match.group(1).replace(".", " dot ")
                return f"link to {domain}"
            return "web link"

        s = re.sub(r"https?://\S+", _replace_url, s)

        # 5. Currency normalization: $42.50 -> "42 dollars and 50 cents", $100 -> "100 dollars"
        s = re.sub(
            r"\$(\d+)\.(\d{2})\b",
            r"\1 dollars and \2 cents",
            s,
        )
        s = re.sub(r"\$(\d+)\b", r"\1 dollars", s)

        # 6. Normalize common percentages and symbols
        s = re.sub(r"(\d+)%", r"\1 percent", s)
        s = re.sub(r"\b&\b", "and", s)
        s = re.sub(r"\b@\b", "at", s)

        # 7. Collapse multiple spaces and trim
        s = re.sub(r"[ \t]+", " ", s)
        s = re.sub(r"\n{2,}", ". ", s)
        s = s.strip()

        return s
