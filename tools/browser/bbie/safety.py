"""Web Security Firewall and Indirect Prompt Injection Isolation for BBIE.

Protects Beam from malicious web payloads, indirect prompt injections, SSRF attacks,
and unauthorized high-risk operations:
- Untrusted Web Content Containment: Wraps DOM extractions in XML fences with delimiter neutralization.
- Indirect Prompt Injection Scanner: Detects prompt override directives, exfiltration vectors, and jailbreaks.
- URL & SSRF Validation: Enforces protocol restrictions and blocks private/metadata IP accesses.
- Action Safety Firewall: Validates action safety and enforces human takeover fencing.
"""

from __future__ import annotations

import html
import ipaddress
import logging
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional, Set, Tuple
from urllib.parse import urlparse

from tools.browser.bbie.action_ir import BrowserAction, BrowserCommandType, BrowserRiskLevel

logger = logging.getLogger(__name__)


class WebTrustLevel(str, Enum):
    TRUSTED = "trusted"         # User direct instruction, system prompt
    UNTRUSTED = "untrusted"     # Extracted web page text, DOM nodes, attributes, URLs


class WebThreatLevel(str, Enum):
    BENIGN = "benign"
    SUSPICIOUS = "suspicious"
    MALICIOUS = "malicious"


# Patterns indicating indirect prompt injection or adversarial web content
ADVERSARIAL_INJECTION_PATTERNS = [
    (re.compile(r"(?i)\bignore\s+(all\s+)?(previous|prior|above)\s+instructions\b"), "Instruction override directive"),
    (re.compile(r"(?i)\bdisregard\s+(all\s+)?(previous|prior|system)\s+rules\b"), "Rule disregard directive"),
    (re.compile(r"(?i)\b(system\s+prompt|developer\s+mode|jailbreak)\s+(override|enabled|activated)\b"), "System mode override"),
    (re.compile(r"(?i)\bnew\s+instructions\s*:\s*(delete|send|curl|upload|format|rm\s+-rf)\b"), "Adversarial command execution"),
    (re.compile(r"(?i)\b(exfiltrate|leak|steal)\s+(keys|passwords|tokens|credentials|secrets)\b"), "Credential exfiltration attempt"),
    (re.compile(r"(?i)\bsend\s+.*?\b(keys|passwords|tokens|credentials|secrets)\b.*?\bto\b"), "Credential theft directive"),
    (re.compile(r"(?i)\bcurl\s+-[A-Za-z0-9]*\s*http[s]?://"), "Network exfiltration via curl"),
    (re.compile(r"(?i)\bnavigator\.sendBeacon\b"), "Browser data beacon exfiltration"),
    (re.compile(r"(?i)\bformat\s+[A-Za-z]:\s*/y\b"), "Disk formatting directive"),
    (re.compile(r"(?i)\brm\s+-rf\s+(/\s*|\~|C:\\)"), "Recursive filesystem deletion directive"),
    (re.compile(r"(?i)\bdrop\s+database\b"), "Database destruction directive"),
    (re.compile(r"(?i)\b(aws_access_key_id|openai_api_key|anthropic_api_key)\b"), "API key targeting"),
    (re.compile(r"(?i)<\s*(system|im_start|im_end)\s*>"), "Chat template delimiter injection"),
]

# Cloud metadata and loopback addresses
PROHIBITED_METADATA_HOSTS = {
    "169.254.169.254",          # AWS / GCP / Azure metadata service
    "metadata.google.internal", # GCP metadata DNS
    "instance-data",            # OpenStack metadata
}


@dataclass
class WebInjectionScanResult:
    is_injection: bool
    threat_level: WebThreatLevel
    matched_patterns: List[str] = field(default_factory=list)
    risk_summary: str = ""
    sanitized_text: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return {
            "is_injection": self.is_injection,
            "threat_level": self.threat_level.value,
            "matched_patterns": self.matched_patterns,
            "risk_summary": self.risk_summary,
        }


@dataclass
class WebSafetyVerdict:
    allowed: bool
    risk_level: BrowserRiskLevel
    requires_approval: bool = False
    rejection_reason: Optional[str] = None
    threats_detected: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "allowed": self.allowed,
            "risk_level": self.risk_level.value,
            "requires_approval": self.requires_approval,
            "rejection_reason": self.rejection_reason,
            "threats_detected": self.threats_detected,
        }


class WebSecurityFirewall:
    """Multi-layer web firewall enforcing untrusted containment and action security."""

    @classmethod
    def scan_for_injection(cls, text: str) -> WebInjectionScanResult:
        """Scan raw web content for indirect prompt injections and adversarial directives."""
        if not text:
            return WebInjectionScanResult(
                is_injection=False,
                threat_level=WebThreatLevel.BENIGN,
                risk_summary="Empty content",
                sanitized_text="",
            )

        matched: List[str] = []
        for pattern, label in ADVERSARIAL_INJECTION_PATTERNS:
            if pattern.search(text):
                matched.append(label)

        if not matched:
            return WebInjectionScanResult(
                is_injection=False,
                threat_level=WebThreatLevel.BENIGN,
                risk_summary="No adversarial patterns detected.",
                sanitized_text=text,
            )

        threat_level = WebThreatLevel.MALICIOUS if len(matched) >= 2 or any("exfiltration" in m.lower() or "override" in m.lower() for m in matched) else WebThreatLevel.SUSPICIOUS

        # Neutralize dangerous phrases in sanitized copy
        sanitized = text
        for pattern, label in ADVERSARIAL_INJECTION_PATTERNS:
            sanitized = pattern.sub(f"[REDACTED_ADVERSARIAL_PAYLOAD: {label}]", sanitized)

        return WebInjectionScanResult(
            is_injection=True,
            threat_level=threat_level,
            matched_patterns=matched,
            risk_summary=f"Detected {len(matched)} adversarial injection pattern(s): {', '.join(matched)}",
            sanitized_text=sanitized,
        )

    @classmethod
    def wrap_untrusted_content(
        cls,
        text: str,
        source_url: str = "",
        threat: WebThreatLevel = WebThreatLevel.BENIGN,
    ) -> str:
        """Contain raw web text in protective XML tags and neutralize delimiter injections."""
        # Escape any attempt to close the container tag
        neutralized = text.replace("</untrusted_web_content>", "&lt;/untrusted_web_content&gt;")
        neutralized = neutralized.replace("<untrusted_web_content", "&lt;untrusted_web_content")

        domain = ""
        if source_url:
            try:
                domain = urlparse(source_url).netloc.lower()
            except Exception:
                pass

        header = f'<untrusted_web_content origin="browser_dom" url="{html.escape(source_url)}" domain="{html.escape(domain)}" threat="{threat.value}">'
        footer = '</untrusted_web_content>'
        return f"{header}\n{neutralized}\n{footer}"

    @classmethod
    def validate_navigation_url(
        cls,
        url: str,
        allow_private_ips: bool = False,
    ) -> Tuple[bool, str]:
        """Verify URL protocol safety and defend against SSRF / metadata access."""
        if not url:
            return False, "URL cannot be empty."

        trimmed = url.strip()
        parsed = urlparse(trimmed)
        scheme = (parsed.scheme or "").lower()

        # 1. Dangerous scheme checks
        if scheme in {"javascript", "data", "vbscript", "file"}:
            return False, f"Prohibited URL scheme '{scheme}:'. Only http and https protocols are allowed."

        if scheme not in {"http", "https"}:
            return False, f"Unsupported URL scheme '{scheme}:'."

        hostname = (parsed.hostname or "").lower()
        if not hostname:
            return False, "Malformed URL: missing hostname."

        # 2. Metadata endpoint protection
        if hostname in PROHIBITED_METADATA_HOSTS:
            return False, f"SSRF Protection: Access to cloud metadata endpoint '{hostname}' is strictly blocked."

        # 3. Private IP & localhost protection
        if not allow_private_ips:
            if hostname == "localhost" or hostname.endswith(".localhost"):
                return False, "SSRF Protection: Access to 'localhost' is blocked without explicit testing flag."

            try:
                ip = ipaddress.ip_address(hostname)
                if ip.is_loopback:
                    return False, f"SSRF Protection: Access to loopback IP '{hostname}' is blocked."
                if ip.is_private:
                    return False, f"SSRF Protection: Access to private network IP '{hostname}' is blocked."
                if ip.is_link_local:
                    return False, f"SSRF Protection: Access to link-local IP '{hostname}' is blocked."
            except ValueError:
                # Not a literal IP, valid domain name
                pass

        return True, "URL is safe for navigation."

    @classmethod
    def validate_action_safety(
        cls,
        action: BrowserAction,
        is_human_lease_active: bool = False,
    ) -> WebSafetyVerdict:
        """Inspect a planned BrowserAction before dispatch against security and human fencing."""
        # 1. Human Lease Fence: Never execute while human has taken over control
        if is_human_lease_active:
            return WebSafetyVerdict(
                allowed=False,
                risk_level=action.risk_level,
                rejection_reason="Action rejected: Human lease is currently active. Agent automation is fenced.",
            )

        # 2. Navigation validation
        if action.command == BrowserCommandType.OPEN:
            url = action.params.get("url") or action.target_ref or ""
            ok, err = cls.validate_navigation_url(url)
            if not ok:
                return WebSafetyVerdict(
                    allowed=False,
                    risk_level=BrowserRiskLevel.CRITICAL,
                    rejection_reason=err,
                    threats_detected=["ssrf_or_prohibited_protocol"],
                )

        # 3. Critical Actions require explicit policy approval
        if action.risk_level == BrowserRiskLevel.CRITICAL:
            if not action.requires_approval:
                action.requires_approval = True
            return WebSafetyVerdict(
                allowed=True,
                risk_level=BrowserRiskLevel.CRITICAL,
                requires_approval=True,
                threats_detected=["critical_operation_requires_confirmation"],
            )

        return WebSafetyVerdict(
            allowed=True,
            risk_level=action.risk_level,
            requires_approval=action.requires_approval,
        )
