"""Provider-agnostic billing recovery links."""
from __future__ import annotations
from dataclasses import dataclass
from typing import Optional

@dataclass
class BillingBlock:
    provider_label: str = ""
    billing_url: Optional[str] = None
    is_beam: bool = False
    provider: str = ""
    def to_dict(self):
        return {"provider_label": self.provider_label, "billing_url": self.billing_url, "is_beam": self.is_beam, "provider": self.provider}

_KNOWN = {
    "openai": ("OpenAI", "https://platform.openai.com/settings/organization/billing"),
    "anthropic": ("Anthropic", "https://console.anthropic.com/settings/billing"),
    "google": ("Google", "https://console.cloud.google.com/billing"),
    "gemini": ("Google", "https://console.cloud.google.com/billing"),
    "xai": ("xAI", "https://console.x.ai"),
    "openrouter": ("OpenRouter", "https://openrouter.ai/settings/credits"),
    "deepseek": ("DeepSeek", "https://platform.deepseek.com/usage"),
    "mistral": ("Mistral", "https://console.mistral.ai/billing"),
    "cohere": ("Cohere", "https://dashboard.cohere.com/billing"),
    "groq": ("Groq", "https://console.groq.com/settings/billing"),
    "together": ("Together", "https://api.together.xyz/settings/billing"),
    "fireworks": ("Fireworks", "https://app.fireworks.ai/settings"),
    "azure": ("Azure", "https://portal.azure.com/#billing"),
    "bedrock": ("AWS Bedrock", "https://console.aws.amazon.com/billing"),
}

# Beam-managed inference removed: no default Beam portal/hosted route.
# Kept for import compatibility; always False.
def is_beam_inference_route(provider, base_url) -> bool:
    return False

def build_billing_block(provider="", base_url="", model="", message=""):
    p = (provider or "").strip().lower()
    label, url = _KNOWN.get(p, ((provider or "").strip() or "Provider", None))
    # try substring match
    if url is None:
        for k, (lab, u) in _KNOWN.items():
            if k in p:
                label, url = lab, u
                break
    return BillingBlock(provider_label=label, billing_url=url, is_beam=False, provider=p)
