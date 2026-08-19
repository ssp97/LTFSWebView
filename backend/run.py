"""Run the FastAPI service with the repository configuration."""

import uvicorn

from app.config import AppConfig
from app.main import app


if __name__ == "__main__":
    config = AppConfig.load()
    uvicorn.run(app, host=config.host, port=config.port)
