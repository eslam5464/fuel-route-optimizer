"""ASGI entry point, for async servers such as uvicorn or daphne.

The project is served with gunicorn (WSGI); this file is kept for completeness.
"""

import os

from django.core.asgi import get_asgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings")

application = get_asgi_application()
