"""CROP application entry point."""

import uvicorn

from src.crop_platform.api import app


def main() -> None:
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="info")


if __name__ == "__main__":
    main()
