"""OpenRouter API key probe shared by Beam tools."""


def check_api_key() -> bool:
    """Return True if OPENROUTER_API_KEY is present.

    Scope-aware: an installed profile secret scope is authoritative under
    multiplex; unscoped calls under multiplex fail closed (``UnscopedSecretError``
    propagates instead of borrowing another profile's key from ``os.environ``).
    """
    from agent.secret_scope import get_secret

    return bool(get_secret("OPENROUTER_API_KEY"))
