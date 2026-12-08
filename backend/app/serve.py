"""Run the local, single-worker demo with its built frontend."""

import copy
import os

import uvicorn


def log_config() -> dict:
    """Uvicorn's own logging config, with this application's logger attached.

    Uvicorn configures handlers for its own loggers only and leaves the root logger
    without one, so everything :mod:`app` logs -- the startup line and the warm-up
    timings a presenter actually wants to see -- was being written nowhere. This adds
    ``app`` to the same handler uvicorn uses, so the two interleave in one stream.
    """
    config = copy.deepcopy(uvicorn.config.LOGGING_CONFIG)
    config["loggers"]["app"] = {
        "handlers": ["default"],
        "level": "INFO",
        "propagate": False,
    }
    return config


def main() -> None:
    """Enable demo mode before Uvicorn imports the application."""
    os.environ["DEMO"] = "1"
    uvicorn.run("app.main:app", host="127.0.0.1", port=8000,
                workers=1, reload=False, log_level="info",
                log_config=log_config())


if __name__ == "__main__":
    main()
