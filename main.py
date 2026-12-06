"""ASGI application entry point; business logic lives in domain/services."""

import uvicorn

from banking_system.web.fastapi_app import app


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
