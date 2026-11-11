"""Run the local, single-worker demo with its built frontend."""

import os

import uvicorn


def main() -> None:
    """Enable demo mode before Uvicorn imports the application."""
    os.environ["DEMO"] = "1"
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000,
                workers=1, reload=False, log_level="info")


if __name__ == "__main__":
    main()
