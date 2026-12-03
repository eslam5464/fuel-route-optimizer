"""Django settings for the fuel route optimizer.

Every value that differs between environments comes from environment variables
(optionally loaded from a local `.env` file). See `.env.example` for the full list.
"""

from pathlib import Path

import environ

BASE_DIR = Path(__file__).resolve().parent.parent

env = environ.Env()
environ.Env.read_env(BASE_DIR / ".env")  # no-op when the file is missing

# --- Core -------------------------------------------------------------------
SECRET_KEY = env.str("DJANGO_SECRET_KEY", default="dev-only-insecure-key-change-me")
DEBUG = env.bool("DJANGO_DEBUG", default=False)
ALLOWED_HOSTS = env.list("DJANGO_ALLOWED_HOSTS", default=["localhost", "127.0.0.1"])

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.staticfiles",
    "rest_framework",
    "routing",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {"context_processors": ["django.template.context_processors.request"]},
    },
]

DATABASES = {"default": env.db("DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}")}
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_I18N = False
USE_TZ = True
STATIC_URL = "static/"

# --- Cache (routing results) -------------------------------------------------
# Local memory by default: zero setup, per-process. Point CACHE_URL at Redis in production.
CACHES = {"default": env.cache("CACHE_URL", default="locmemcache://fuel-route")}
# Douglas-Peucker tolerance for the returned route line (0.02 mi = ~30 m).
ROUTE_SIMPLIFY_TOLERANCE_MILES = env.float("ROUTE_SIMPLIFY_TOLERANCE_MILES", default=0.02)
ROUTE_CACHE_TIMEOUT_SECONDS = env.int("ROUTE_CACHE_TIMEOUT_SECONDS", default=60 * 60 * 24)

# --- Django REST Framework ----------------------------------------------------
# Public, read-only API: no authentication, JSON only.
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": [],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "UNAUTHENTICATED_USER": None,
}

# --- Routing provider -------------------------------------------------------
# With ORS_API_KEY set we use OpenRouteService; without it we fall back to the
# public OSRM server so the project runs with no key at all.
ORS_API_KEY = env.str("ORS_API_KEY", default="")
# HeiGIT host. The old api.openrouteservice.org host returns 410 Gone since November 2026.
ORS_BASE_URL = env.str("ORS_BASE_URL", default="https://api.heigit.org")
# driving-hgv = heavy goods vehicle (truck) routing; driving-car also works.
ORS_PROFILE = env.str("ORS_PROFILE", default="driving-hgv")
OSRM_BASE_URL = env.str("OSRM_BASE_URL", default="https://router.project-osrm.org")
ROUTING_TIMEOUT_SECONDS = env.float("ROUTING_TIMEOUT_SECONDS", default=15.0)

# --- Fuel model ---------------------------------------------------------------
TANK_RANGE_MILES = env.float("TANK_RANGE_MILES", default=500.0)
MILES_PER_GALLON = env.float("MILES_PER_GALLON", default=10.0)
# Fraction of a full tank at departure (1.0 = full, 0.0 = empty).
START_FUEL_FRACTION = env.float("START_FUEL_FRACTION", default=1.0)
# Whether the fuel already in the tank at departure counts toward total cost.
COST_START_FUEL = env.bool("COST_START_FUEL", default=False)
# Max distance a station may be from the route to be considered.
CORRIDOR_MILES = env.float("CORRIDOR_MILES", default=10.0)

# --- Data files ---------------------------------------------------------------
DATA_DIR = BASE_DIR / "data"
FUEL_PRICES_CSV = env.path(
    "FUEL_PRICES_CSV", default=DATA_DIR / "fuel-prices-for-be-assessment.csv"
)
GAZETTEER_FILE = env.path("GAZETTEER_FILE", default=DATA_DIR / "us_places.csv")

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"simple": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "simple"}},
    "loggers": {
        "routing": {"handlers": ["console"], "level": env.str("LOG_LEVEL", default="INFO")}
    },
}
