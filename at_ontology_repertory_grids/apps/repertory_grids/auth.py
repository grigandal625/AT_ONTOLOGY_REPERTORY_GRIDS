from asgiref.sync import async_to_sync
from rest_framework.authentication import TokenAuthentication

from at_ontology_structure.apps.course_structure.auth import ATUser
from at_ontology_structure.apps.course_structure.auth import (
    get_user_data_with_component,
)
from at_ontology_structure.apps.course_structure.auth import (
    verify_token_with_component,
)
from at_ontology_structure.apps.course_structure.exceptions import ServiceUnavailable


def get_component_from_request(request):
    scope = getattr(request, "scope", None)
    if scope is None:
        underlying = getattr(request, "_request", None)
        scope = getattr(underlying, "scope", None)
    components = scope.get("components", {}) if scope else {}
    component = components.get("ATOntologyRepertoryGrids")
    if component is None:
        raise ServiceUnavailable("Компонент ATOntologyRepertoryGrids недоступен")
    return component


class ATTokenAuthentication(TokenAuthentication):
    keyword = "Token"

    def authenticate(self, request):
        self.request = request
        return super().authenticate(request)

    def authenticate_credentials(self, key):
        return async_to_sync(self.aauthenticate_credentials)(key)

    async def aauthenticate_credentials(self, key):
        component = get_component_from_request(self.request)
        user_id = await verify_token_with_component(component, key)
        user_data = await get_user_data_with_component(component, key)
        return (
            ATUser(
                id=user_id,
                username=user_data.get("username"),
                is_superuser=bool(user_data.get("is_superuser", False)),
                user_data=user_data,
            ),
            key,
        )
