"""ASGI entry point. Run: uvicorn friis.api.main:app --reload"""

from friis.api.app import create_app

app = create_app()
