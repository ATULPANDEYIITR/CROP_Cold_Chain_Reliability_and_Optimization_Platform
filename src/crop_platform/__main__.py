"""Run the CROP service with python -m src.crop_platform."""

import uvicorn

from .api import app


if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")
