import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv()

BASE_DIR = Path(__file__).resolve().parent.parent.parent
CWD = Path(os.getcwd()).resolve()

SECRET_KEY = os.getenv("SECRET_KEY", "django-insecure-at-ontology-repertory-grids-dev")
DEBUG = os.getenv("DEBUG", "true").lower() == "true"
ALLOWED_HOSTS = [
    host.strip() for host in os.getenv("ALLOWED_HOSTS", "*").split(",") if host.strip()
]

LOCALE_PATHS = [
    Path(__file__).resolve().parent.parent / "locale",
]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "rest_framework.authtoken",
    "adrf",
    "django_filters",
    "drf_spectacular",
    "corsheaders",
    "at_ontology.apps.ontology_model",
    "at_ontology.apps.ontology",
    "at_ontology_structure.apps.course_structure.apps.CourseStructureConfig",
    "at_ontology_repertory_grids.apps.repertory_grids.apps.RepertoryGridsConfig",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "corsheaders.middleware.CorsMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.locale.LocaleMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

X_FRAME_OPTIONS = "SAMEORIGIN"
STATIC_ROOT = CWD / "staticfiles"
STATIC_URL = "static/"

ROOT_URLCONF = "at_ontology_repertory_grids.base_server.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ],
        },
    },
]

WSGI_APPLICATION = "at_ontology_repertory_grids.base_server.wsgi.application"


def _sqlite_name(env_name: str, default_name: str) -> Path:
    raw_name = os.getenv(env_name, str(CWD / default_name))
    if not raw_name.endswith(".db") and not raw_name.endswith(".sqlite3"):
        raw_name += ".sqlite3"
    path = Path(raw_name)
    if not path.is_absolute():
        path = CWD / path
    return path


SQLITE_CONFIG = {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": _sqlite_name("DB_NAME", "at_ontology_repertory_grids.sqlite3"),
}

POSTGRES_CONFIG = {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": os.getenv("DB_NAME", "at_ontology_repertory_grids"),
    "USER": os.getenv("DB_USER", "at_ontology_repertory_grids"),
    "PASSWORD": os.getenv("DB_PASS"),
    "HOST": os.getenv("DB_HOST", "postgres"),
    "PORT": os.getenv("DB_PORT", "5432"),
}

db_engine = os.getenv("DB_ENGINE", default="sqlite")
default_db = {"postgres": POSTGRES_CONFIG, "sqlite": SQLITE_CONFIG}[db_engine]

ONTOLOGY_SQLITE_CONFIG = {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": _sqlite_name("ONTOLOGY_DB_NAME", "at_ontology.sqlite3"),
}

ONTOLOGY_POSTGRES_CONFIG = {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": os.getenv("ONTOLOGY_DB_NAME", "at_ontology"),
    "USER": os.getenv("ONTOLOGY_DB_USER", "at_ontology"),
    "PASSWORD": os.getenv("ONTOLOGY_DB_PASS"),
    "HOST": os.getenv("ONTOLOGY_DB_HOST", "postgres"),
    "PORT": os.getenv("ONTOLOGY_DB_PORT", "5432"),
}

ontology_db_engine = os.getenv("ONTOLOGY_DB_ENGINE", default="sqlite")
ontology_db = {
    "postgres": ONTOLOGY_POSTGRES_CONFIG,
    "sqlite": ONTOLOGY_SQLITE_CONFIG,
}[ontology_db_engine]

STRUCTURE_SQLITE_CONFIG = {
    "ENGINE": "django.db.backends.sqlite3",
    "NAME": _sqlite_name("STRUCTURE_DB_NAME", "at_ontology_structure.sqlite3"),
}

STRUCTURE_POSTGRES_CONFIG = {
    "ENGINE": "django.db.backends.postgresql",
    "NAME": os.getenv("STRUCTURE_DB_NAME", "at_ontology_structure"),
    "USER": os.getenv("STRUCTURE_DB_USER", "at_ontology_structure"),
    "PASSWORD": os.getenv("STRUCTURE_DB_PASS"),
    "HOST": os.getenv("STRUCTURE_DB_HOST", "postgres"),
    "PORT": os.getenv("STRUCTURE_DB_PORT", "5432"),
}

structure_db_engine = os.getenv("STRUCTURE_DB_ENGINE", default="sqlite")
structure_db = {
    "postgres": STRUCTURE_POSTGRES_CONFIG,
    "sqlite": STRUCTURE_SQLITE_CONFIG,
}[structure_db_engine]

DATABASES = {
    "default": default_db,
    "ontology": ontology_db,
    "structure": structure_db,
}

DATABASE_ROUTERS = [
    "at_ontology_repertory_grids.base_server.db_router.DBRouter",
]

AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"
    },
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator"},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

LANGUAGE_CODE = "ru-ru"
TIME_ZONE = "UTC"
USE_I18N = True
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

CORS_ALLOW_ALL_ORIGINS = os.getenv("CORS_ALLOW_ALL_ORIGINS", "true").lower() == "true"
CORS_ALLOWED_ORIGINS = [
    origin.strip()
    for origin in os.getenv("CORS_ALLOWED_ORIGINS", "").split(",")
    if origin.strip()
]

REST_FRAMEWORK = {
    "DEFAULT_SCHEMA_CLASS": "at_ontology.base_server.autoschema.AutoSchema",
    "DEFAULT_AUTHENTICATION_CLASSES": [
        "at_ontology_repertory_grids.apps.repertory_grids.auth.ATTokenAuthentication",
    ],
}

SPECTACULAR_SETTINGS = {
    "TITLE": "AT Ontology Repertory Grids API",
    "DESCRIPTION": "API for adaptive repertory grid method component (F_am)",
    "VERSION": "0.1.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "SCHEMA_PATH_PREFIX": r"/api/",
}
