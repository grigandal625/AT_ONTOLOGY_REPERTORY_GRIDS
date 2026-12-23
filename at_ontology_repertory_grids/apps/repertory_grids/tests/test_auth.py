import asyncio
from types import SimpleNamespace
from unittest.mock import AsyncMock
from unittest.mock import patch

from django.test import SimpleTestCase
from rest_framework.exceptions import AuthenticationFailed

from at_ontology_structure.apps.course_structure.exceptions import ServiceUnavailable
from at_ontology_repertory_grids.apps.repertory_grids import auth


class AuthAdapterTest(SimpleTestCase):
    def test_get_component_from_request_reads_scope(self):
        component = object()
        request = SimpleNamespace(
            scope={"components": {"ATOntologyRepertoryGrids": component}}
        )
        assert auth.get_component_from_request(request) is component

    def test_missing_component_raises_503(self):
        request = SimpleNamespace(scope={"components": {}})
        with self.assertRaises(ServiceUnavailable):
            auth.get_component_from_request(request)

    def test_aauthenticate_credentials_returns_at_user(self):
        request = SimpleNamespace(
            scope={"components": {"ATOntologyRepertoryGrids": object()}}
        )
        authenticator = auth.ATTokenAuthentication()
        authenticator.request = request
        with patch.object(
            auth, "verify_token_with_component", new=AsyncMock(return_value=42)
        ), patch.object(
            auth,
            "get_user_data_with_component",
            new=AsyncMock(return_value={"username": "u", "is_superuser": True}),
        ):
            user, key = asyncio.run(authenticator.aauthenticate_credentials("tok"))
        assert user.id == 42
        assert user.pk == 42
        assert user.is_authenticated is True
        assert user.is_anonymous is False
        assert user.username == "u"
        assert user.is_superuser is True
        assert key == "tok"

    def test_auth_errors_propagate(self):
        request = SimpleNamespace(
            scope={"components": {"ATOntologyRepertoryGrids": object()}}
        )
        authenticator = auth.ATTokenAuthentication()
        authenticator.request = request
        with patch.object(
            auth,
            "verify_token_with_component",
            new=AsyncMock(side_effect=AuthenticationFailed("bad")),
        ):
            with self.assertRaises(AuthenticationFailed):
                asyncio.run(authenticator.aauthenticate_credentials("bad"))
        with patch.object(
            auth,
            "verify_token_with_component",
            new=AsyncMock(side_effect=ServiceUnavailable("down")),
        ):
            with self.assertRaises(ServiceUnavailable):
                asyncio.run(authenticator.aauthenticate_credentials("tok"))
