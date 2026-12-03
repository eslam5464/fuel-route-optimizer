"""WSGI entry point. Also warms the station index so the first request is fast."""

import logging
import os

from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_wsgi_application()

logger = logging.getLogger("routing")


def _warm_up() -> None:
    """Build the in-memory station index at startup instead of on the first request.

    With gunicorn --preload this runs once in the master process, and the workers
    share the built index. If the tables do not exist yet (not migrated), it logs a
    warning and the first request builds the index instead.
    """
    from django.db import DatabaseError

    from routing.services.station_index import get_station_index

    try:
        index = get_station_index()
    except DatabaseError:
        # functools.cache does not store exceptions, so the next call tries again.
        logger.warning("Station index not warmed: database not ready")
        return
    logger.info("Station index ready: %d stations", len(index))


_warm_up()
