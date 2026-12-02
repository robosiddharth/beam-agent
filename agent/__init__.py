"""Agent internals extracted from run_agent.py so it stays focused on AIAgent."""

# jiter_preload is invoked lazily on first streaming/agent use (or via
# web_server_boot.warm_backend_modules) instead of at package import time.

