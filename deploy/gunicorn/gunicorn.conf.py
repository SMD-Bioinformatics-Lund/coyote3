"""Gunicorn hooks for deployments that still run through Gunicorn."""


def when_ready(server):
    """Log the Gunicorn readiness marker through the server logger.

    Args:
        server: Gunicorn server exposing the logger used for the informational message.

    Notes:
        Does not configure application logging; runtime setup owns that configuration.
    """
    server.log.info("coyote4 gunicorn ready")
