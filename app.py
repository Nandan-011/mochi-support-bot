"""Entry point for hosts that look for `app` at the project root (e.g. Vercel).

Locally you can also run: uvicorn support_bot.app:app --reload
"""
from support_bot.app import app  # noqa: F401
