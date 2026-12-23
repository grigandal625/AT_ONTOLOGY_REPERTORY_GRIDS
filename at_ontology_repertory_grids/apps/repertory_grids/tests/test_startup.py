import os
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.test import TestCase

from at_ontology.apps.ontology_model.models import OntologyModel
from at_ontology_repertory_grids.apps.repertory_grids.models import (
    RepertoryGridModelSettings,
)
from at_ontology_repertory_grids.core.startup import (
    DEFAULT_SUPERUSER_PASSWORD,
    DEFAULT_SUPERUSER_USERNAME,
    prepare_environment,
)


class StartupTest(TestCase):
    databases = {"default", "ontology", "structure"}

    def test_prepare_environment_loads_models_and_creates_admin(self):
        first = prepare_environment()
        assert "normative-types" in first["models"]
        assert "applied-course-discipline-types-v20_12_2026" in first["models"]
        assert OntologyModel.objects.filter(name="normative-types").exists()
        assert RepertoryGridModelSettings.objects.count() == 0
        User = get_user_model()
        user = User.objects.get(username=DEFAULT_SUPERUSER_USERNAME)
        assert user.is_superuser
        assert user.check_password(DEFAULT_SUPERUSER_PASSWORD)
        second = prepare_environment()
        assert second["models"] == []
        assert User.objects.filter(username=DEFAULT_SUPERUSER_USERNAME).count() == 1

    def test_prepare_environment_updates_existing_superuser_from_env(self):
        User = get_user_model()
        User.objects.create_superuser(
            username="admin", email="old@example.com", password="old-password"
        )
        with patch.dict(
            os.environ,
            {
                "DJANGO_SUPERUSER_USERNAME": "admin",
                "DJANGO_SUPERUSER_EMAIL": "new@example.com",
                "DJANGO_SUPERUSER_PASSWORD": "new-password",
            },
        ):
            prepare_environment()
        user = User.objects.get(username="admin")
        assert user.email == "new@example.com"
        assert user.check_password("new-password")
        assert user.is_superuser
