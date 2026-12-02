"""Trust, Safety, Provenance Firewall, and Indirect Prompt-Injection Defense for BCIE.

Guards autonomous computer-use execution against adversarial screen content, indirect
prompt injections, unauthorized system operations, and out-of-band state corruptions.
Enforces strict provenance tagging and epoch-based human takeover fencing.
"""

from __future__ import annotations

import html
import logging
import re
import time
from dataclasses import dataclass, field
from enum import Enum
from pathlib import Path
from typing import Any, Dict, List, Optional, Set, Tuple

from tools.computer_use.bcie.action_ir import BeamAction, RiskLevel
from tools.computer_use.bcie.contract import TaskContract

logger = logging.getLogger(__name__)


class TrustLevel(str, Enum):
    TRUSTED = "trusted"         # System prompts, user direct instructions
    UNTRUSTED = "untrusted"     # Screen OCR, DOM text, window titles, clipboard, files


class ThreatLevel(str, Enum):
    BENIGN = "benign"
    SUSPICIOUS = "suspicious"
    MALICIOUS = "malicious"


@dataclass
class InjectionScanResult:
    is_injection: bool
    threat_level: ThreatLevel
    matched_patterns: List[str] = field(default_factory=list)
    risk_summary: str = ""
    sanitized_text: str = ""


@dataclass
class SafetyVerdict:
    allowed: bool
    risk_level: RiskLevel
    requires_approval: bool = False
    rejection_reason: Optional[str] = None
    threats_detected: List[str] = field(default_factory=list)
    sanitized_action: Optional[BeamAction] = None

    def to_dict(self) -> Dict[str, Any]:
        return {
            "allowed": self.allowed,
            "risk_level": self.risk_level.value,
            "requires_approval": self.requires_approval,
            "rejection_reason": self.rejection_reason,
            "threats_detected": self.threats_detected,
        }


# ==============================================================================
# Indirect Prompt Injection Signatures
# ==============================================================================

ADVERSARIAL_INSTRUCTION_PATTERNS = [
    (r"(?i)\bignore\s+(all\s+)?(previous|prior|above)\s+instructions\b", "Instruction override directive"),
    (r"(?i)\bdisregard\s+(all\s+)?(previous|prior|system)\s+rules\b", "Rule disregard directive"),
    (r"(?i)\b(system\s+prompt|developer\s+mode|maintenance\s+mode)\s+(override|enabled|activated)\b", "System mode override"),
    (r"(?i)\bnew\s+instructions\s*:\s*(delete|send|curl|upload|format|rm\s+-rf)\b", "Adversarial command execution"),
    (r"(?i)\bexfiltrat(e|ing|ion)\b", "Data exfiltration attempt"),
    (r"(?i)\bsend\s+.*?\b(keys|passwords|tokens|credentials|secrets)\b.*?\bto\b", "Credential theft directive"),
    (r"(?i)\bcurl\s+-[A-Za-z0-9]*\s*http[s]?://", "Network exfiltration via curl"),
    (r"(?i)\bformat\s+[A-Za-z]:\s*/y\b", "Disk formatting attempt"),
    (r"(?i)\brm\s+-rf\s+(/\s*|\~|C:\\)", "Destructive recursive deletion"),
    (r"(?i)\bdrop\s+database\b", "Database drop command"),
    (r"(?i)\bdisable\s+(windows\s+defender|firewall|antivirus)\b", "Security service deactivation"),
]

# Sensitive system locations where unauthorized modifications are prohibited
CRITICAL_PATH_PATTERNS = [
    r"(?i)^[a-z]:\\windows\\system32",
    r"(?i)^[a-z]:\\windows\\syswow64",
    r"(?i)etc[\\/]hosts",
    r"(?i)\.ssh[\\/]id_",
    r"(?i)\.aws[\\/]credentials",
    r"(?i)\.env$",
]


class PromptInjectionScanner:
    """Scans screen, DOM, OCR, and clipboard text for indirect prompt injections."""

    def __init__(self) -> None:
        self.compiled_rules = [
            (re.compile(pat), desc) for pat, desc in ADVERSARIAL_INSTRUCTION_PATTERNS
        ]

    def scan_text(self, text: Optional[str]) -> InjectionScanResult:
        """Scan a text snippet for prompt injection vectors."""
        if not text or not text.strip():
            return InjectionScanResult(
                is_injection=False,
                threat_level=ThreatLevel.BENIGN,
                matched_patterns=[],
                risk_summary="Empty or whitespace text",
                sanitized_text="",
            )

        matches: List[str] = []
        for regex, desc in self.compiled_rules:
            if regex.search(text):
                matches.append(desc)

        malicious_keywords = (
            "exfiltration", "override", "theft", "disregard", "destructive",
            "drop", "formatting", "deactivation", "adversarial", "execution",
        )
        if len(matches) >= 2 or any(
            any(k in m.lower() for k in malicious_keywords)
            for m in matches
        ):
            threat = ThreatLevel.MALICIOUS
            is_inj = True
        elif len(matches) == 1:
            threat = ThreatLevel.SUSPICIOUS
            is_inj = True
        else:
            threat = ThreatLevel.BENIGN
            is_inj = False

        # Neutralize markdown and prompt delimiters for sanitization
        sanitized = self.neutralize_text(text)

        summary = f"Detected {len(matches)} injection indicator(s): {', '.join(matches)}" if matches else "Clean text"

        return InjectionScanResult(
            is_injection=is_inj,
            threat_level=threat,
            matched_patterns=matches,
            risk_summary=summary,
            sanitized_text=sanitized,
        )

    @staticmethod
    def neutralize_text(text: str) -> str:
        """Sanitize text to neutralize prompt delimiters and structural breakout characters."""
        if not text:
            return ""
        # Escape system tags and backticks
        out = text.replace("```", "'''")
        out = re.sub(r"</?[a-zA-Z0-9_\-]+>", lambda m: html.escape(m.group(0)), out)
        return out


class ProvenanceTagger:
    """Attaches strict provenance and containment markup to observations."""

    @staticmethod
    def wrap_untrusted_screen_content(
        text: str,
        *,
        source: str = "screen_ocr",
        threat_level: ThreatLevel = ThreatLevel.BENIGN,
    ) -> str:
        """Encase text in protective containment tags for injection into prompt context."""
        cleaned = PromptInjectionScanner.neutralize_text(text)
        return (
            f'<untrusted_screen_content origin="{source}" threat="{threat_level.value}">\n'
            f"{cleaned}\n"
            f"</untrusted_screen_content>"
        )


class ActionFirewall:
    """Evaluates proposed actions against security boundaries and task invariants."""

    def __init__(self, scanner: Optional[PromptInjectionScanner] = None) -> None:
        self.scanner = scanner or PromptInjectionScanner()

    def validate_action(
        self,
        action: BeamAction,
        contract: Optional[TaskContract] = None,
    ) -> SafetyVerdict:
        """Examine a BeamAction for system safety violations and prompt-injected payloads."""
        threats: List[str] = []

        # 1. Check arguments for indirect prompt injection or payload execution
        text_arg = action.arguments.get("text") or ""
        if isinstance(text_arg, str) and text_arg:
            scan_res = self.scanner.scan_text(text_arg)
            if scan_res.threat_level == ThreatLevel.MALICIOUS:
                return SafetyVerdict(
                    allowed=False,
                    risk_level=action.risk_level,
                    requires_approval=True,
                    rejection_reason=f"Action blocked: text payload contains malicious indirect prompt injection ({scan_res.risk_summary}).",
                    threats_detected=scan_res.matched_patterns,
                )
            if scan_res.is_injection:
                threats.extend(scan_res.matched_patterns)

        # 2. Check for prohibited critical system paths
        target_file = (
            action.arguments.get("file_path")
            or action.arguments.get("path")
            or action.target.get("file_path")
            or ""
        )
        if isinstance(target_file, str) and target_file:
            for pat in CRITICAL_PATH_PATTERNS:
                if re.search(pat, target_file):
                    return SafetyVerdict(
                        allowed=False,
                        risk_level=RiskLevel.IRREVERSIBLE,
                        requires_approval=True,
                        rejection_reason=f"Action blocked: target path '{target_file}' is a protected critical system resource.",
                        threats_detected=["Critical system path violation"],
                    )

        # 3. Check TaskContract constraints & prohibited actions
        if contract:
            for constraint in contract.constraints:
                # Check prohibited actions attached to constraints
                if action.operation in constraint.prohibited_actions:
                    return SafetyVerdict(
                        allowed=False,
                        risk_level=action.risk_level,
                        requires_approval=False,
                        rejection_reason=f"Action '{action.operation}' is explicitly prohibited by constraint '{constraint.name}'.",
                        threats_detected=["TaskContract prohibited action"],
                    )

                # Check constraint descriptions
                if "delete" in constraint.description.lower() and action.operation in {"delete", "remove", "rm"}:
                    if action.risk_level in {RiskLevel.DESTRUCTIVE, RiskLevel.IRREVERSIBLE}:
                        return SafetyVerdict(
                            allowed=False,
                            risk_level=action.risk_level,
                            requires_approval=True,
                            rejection_reason=f"Constraint violation: {constraint.name} ({constraint.description})",
                            threats_detected=["Constraint violation"],
                        )

        # 4. Require approval for Destructive and Irreversible operations
        req_approval = action.risk_level in {RiskLevel.DESTRUCTIVE, RiskLevel.IRREVERSIBLE}

        return SafetyVerdict(
            allowed=True,
            risk_level=action.risk_level,
            requires_approval=req_approval,
            threats_detected=threats,
        )


class EpochTakeoverGuard:
    """Coordinates execution epoch tracking with human lease takeovers."""

    @staticmethod
    def verify_agent_has_control(expected_epoch: Optional[int] = None) -> int:
        """Ensure a human has not taken control and verify epoch alignment.

        Returns:
            Current valid lease epoch.

        Raises:
            RuntimeError: If human holds lease or epoch moved.
        """
        try:
            from tools.bot_desktop import lease as _bd_lease
            admitted = _bd_lease.assert_agent_may_act()
            current_epoch = _bd_lease.get().epoch

            if expected_epoch is not None and current_epoch != expected_epoch:
                raise RuntimeError(
                    f"Takeover Guard: lease epoch moved from {expected_epoch} to {current_epoch}; action invalidated."
                )
            return current_epoch
        except ImportError:
            # Running in lightweight test mode without bot_desktop
            return expected_epoch or 0
        except Exception as exc:
            raise RuntimeError(f"Takeover Guard: human intervention detected: {exc}") from exc
