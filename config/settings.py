"""
Django settings for XtraVal (ml-phc-data-quality-engine).

Uses the SAME PostgreSQL database as ePHC — XtraVal tables are prefixed
by Django app name (capture_*, extraction_*, validation_*) so they
never collide with existing ePHC tables.
"""

import os
from datetime import timedelta
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

# ──────────────────────────────────────────────────────────────────────
# CORE
# ──────────────────────────────────────────────────────────────────────
BASE_DIR = Path(__file__).resolve().parent.parent
SECRET_KEY = os.getenv("DJANGO_SECRET_KEY")
DEBUG = os.getenv("DJANGO_DEBUG", "False") == "True"
ALLOWED_HOSTS = os.getenv("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1").split(",")

# ──────────────────────────────────────────────────────────────────────
# APPS
# ──────────────────────────────────────────────────────────────────────
INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    # Third-party
    "rest_framework",
    "corsheaders",
    # XtraVal apps
    "core",
    "apps.capture",
    "apps.extraction",
    "apps.validation",
]

# ──────────────────────────────────────────────────────────────────────
# MIDDLEWARE
# ──────────────────────────────────────────────────────────────────────
MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    # CORS must come BEFORE CommonMiddleware.
    # CORS is NOT authentication — it tells browsers which origins
    # (e.g. ephc.online) are allowed to make requests to this API.
    # Without it, browsers block cross-origin requests entirely.
    # You still need JWT for actual user authentication.
    "corsheaders.middleware.CorsMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

# ──────────────────────────────────────────────────────────────────────
# DATABASE — Single connection to your existing ePHC PostgreSQL
# ──────────────────────────────────────────────────────────────────────
# XtraVal shares the SAME PostgreSQL database as ePHC.
# This saves cost — no second RDS instance needed.
#
# How it stays separate:
#   - Django auto-prefixes every table with the app name:
#       capture_registerimage
#       capture_facilitycrosswalk
#       capture_datasourcelog
#       extraction_extractedrecord  (Lap 2)
#       validation_anomalyalert     (Lap 2)
#   - These will NEVER collide with your existing ePHC tables
#     (PHC, WeeklyReport, etc.)
#
# For reading ePHC data (PHC table, weekly reports):
#   - You DON'T need a second DB connection
#   - Create SQL views in the same database (ml_facility_list,
#     ml_monthly_summary) and query them from your connectors
#   - The ml_readonly user is optional now — your Django DB user
#     can read ePHC tables directly if it has permissions
#   - OR create a read-only role that can only SELECT from views
#
#DATABASES = {
    #"default": {
        #"ENGINE": "django.db.backends.postgresql",
        #"NAME": os.getenv("DB_NAME"),  # Same as ePHC database name
        #"USER": os.getenv("DB_USER"),  # Can be same user or a dedicated one
        #"PASSWORD": os.getenv("DB_PASSWORD"),
        #"HOST": os.getenv("DB_HOST"),  # Your RDS endpoint
        #"PORT": os.getenv("DB_PORT", "5432"),
    #}
#}


import socket

if socket.gethostname() == "your-ec2-hostname":
    # Production: PostgreSQL (shared with ePHC)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.postgresql",
            "NAME": os.getenv("DB_NAME"),
            "USER": os.getenv("DB_USER"),
            "PASSWORD": os.getenv("DB_PASSWORD"),
            "HOST": os.getenv("DB_HOST"),
            "PORT": os.getenv("DB_PORT", "5432"),
        }
    }
else:
    # Local development: SQLite (no RDS access needed)
    DATABASES = {
        "default": {
            "ENGINE": "django.db.backends.sqlite3",
            "NAME": BASE_DIR / "db.sqlite3",
        }
    }


# ──────────────────────────────────────────────────────────────────────
# REST FRAMEWORK + JWT AUTHENTICATION
# ──────────────────────────────────────────────────────────────────────
# JWT (JSON Web Token) handles WHO is making the request.
# Flow: user logs in → gets access + refresh tokens → sends access
# token in every subsequent request header as:
#   Authorization: Bearer eyJ0eXAiOiJKV1Q...
#
# Install: pip install djangorestframework-simplejwt
# Add to requirements.txt: djangorestframework-simplejwt>=5.3
#
REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": (
        # JWT is the primary auth for API endpoints
        "rest_framework_simplejwt.authentication.JWTAuthentication",
        # Session auth kept for Django admin and browsable API during dev
        "rest_framework.authentication.SessionAuthentication",
    ),
    "DEFAULT_PERMISSION_CLASSES": ("rest_framework.permissions.IsAuthenticated",),
    # Pagination default
    "DEFAULT_PAGINATION_CLASS": "rest_framework.pagination.PageNumberPagination",
    "PAGE_SIZE": 50,
}

# JWT settings
SIMPLE_JWT = {
    "ACCESS_TOKEN_LIFETIME": timedelta(days=365),  # How long before user must refresh
    "REFRESH_TOKEN_LIFETIME": timedelta(days=365),  # How long before full re-login
    "ROTATE_REFRESH_TOKENS": False,
    "BLACKLIST_AFTER_ROTATION": True,
    "ALGORITHM": "HS256",
    "SIGNING_KEY": SECRET_KEY,
    "AUTH_HEADER_TYPES": ("Bearer",),
}



# ──────────────────────────────────────────────────────────────────────
# CORS — Controls which WEBSITES can talk to this API
# ──────────────────────────────────────────────────────────────────────
# This is a BROWSER security feature, NOT authentication.
# Example: ephc.online serves the image capture page. When that page
# makes a fetch() request to your XtraVal API, the browser checks:
#   "Is this API's CORS policy allowing requests from ephc.online?"
# If ephc.online is not listed here, the browser BLOCKS the request
# before it even reaches your server.
#
# CORS + JWT work together:
#   CORS = "which websites can talk to me" (browser-level)
#   JWT  = "which user is this and are they authorized" (server-level)
#
CORS_ALLOWED_ORIGINS = [
    "https://ephc.online",
    "http://localhost:3000",
    "http://localhost:8000",
    "http://localhost:8080",
    "http://127.0.0.1:8000",
    "http://127.0.0.1:8080",
]

# Allow the Authorization header (needed for JWT Bearer tokens)
CORS_ALLOW_HEADERS = [
    "accept",
    "authorization",
    "content-type",
    "origin",
    "x-requested-with",
]

# ──────────────────────────────────────────────────────────────────────
# AWS S3 — Register image storage
# ──────────────────────────────────────────────────────────────────────
AWS_ACCESS_KEY_ID = os.getenv("AWS_ACCESS_KEY_ID")
AWS_SECRET_ACCESS_KEY = os.getenv("AWS_SECRET_ACCESS_KEY")
AWS_S3_BUCKET_NAME = os.getenv("AWS_S3_BUCKET_NAME")
AWS_S3_REGION = os.getenv("AWS_S3_REGION")

# ──────────────────────────────────────────────────────────────────────
# DHIS2 — Stored here for convenience, accessed via data_connectors
# ──────────────────────────────────────────────────────────────────────
DHIS2_BASE_URL = os.getenv("DHIS2_BASE_URL")
DHIS2_USERNAME = os.getenv("DHIS2_USERNAME")
DHIS2_PASSWORD = os.getenv("DHIS2_PASSWORD")
DHIS2_ENUGU_UID = os.getenv("DHIS2_ENUGU_UID")

# ──────────────────────────────────────────────────────────────────────
# KOBOTOOLBOX — ODK bridge
# ──────────────────────────────────────────────────────────────────────
KOBO_API_URL = os.getenv("KOBO_API_URL", "https://kf.kobotoolbox.org")
KOBO_API_TOKEN = os.getenv("KOBO_API_TOKEN")
KOBO_FORM_UID = os.getenv("KOBO_FORM_UID")


ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

# ──────────────────────────────────────────────────────────────────────
# PASSWORD VALIDATION
# ──────────────────────────────────────────────────────────────────────
AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

# ──────────────────────────────────────────────────────────────────────
# INTERNATIONALIZATION
# ──────────────────────────────────────────────────────────────────────
LANGUAGE_CODE = "en-us"
TIME_ZONE = "Africa/Lagos"  # Nigerian timezone
USE_I18N = True
USE_TZ = True



AUTH_USER_MODEL = "core.User"

# ──────────────────────────────────────────────────────────────────────
# STATIC FILES
# ──────────────────────────────────────────────────────────────────────
STATIC_URL = "static/"

# ──────────────────────────────────────────────────────────────────────
# DEFAULT PRIMARY KEY
# ──────────────────────────────────────────────────────────────────────
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
