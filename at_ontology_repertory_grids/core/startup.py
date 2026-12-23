DEFAULT_SUPERUSER_USERNAME = "admin"
DEFAULT_SUPERUSER_PASSWORD = "1=qpALzm"
DEFAULT_SUPERUSER_EMAIL = "admin@example.com"


def preload_standard_models() -> list[str]:
    from at_ontology.model_definitions import load_standard_models_if_missing

    return load_standard_models_if_missing()


def ensure_default_superuser():
    from django.contrib.auth import get_user_model

    User = get_user_model()
    if not User.objects.filter(username=DEFAULT_SUPERUSER_USERNAME).exists():
        return User.objects.create_superuser(
            username=DEFAULT_SUPERUSER_USERNAME,
            email=DEFAULT_SUPERUSER_EMAIL,
            password=DEFAULT_SUPERUSER_PASSWORD,
        )
    return None


def prepare_environment() -> dict:
    loaded_models = preload_standard_models()
    ensure_default_superuser()
    return {"models": loaded_models}
