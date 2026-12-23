from at_queue.core.at_component import ATComponent
from rest_framework import exceptions


class ComponentMixin:
    component_name: str | None = None

    @property
    def component(self) -> ATComponent:
        scope = getattr(self.request, "scope", None)
        components = scope.get("components", {}) if scope else {}
        component = None
        if self.component_name:
            component = components.get(self.component_name)
            if not component:
                for candidate in components.values():
                    if (
                        candidate.__class__.__name__ == self.component_name
                        or getattr(candidate, "name", None) == self.component_name
                    ):
                        component = candidate
                        break
            if not component:
                raise exceptions.APIException(
                    f"Component {self.component_name} not found"
                )
        else:
            component = next(iter(components.values()), None)
            if not component:
                raise exceptions.APIException("Component not found")
        return component
