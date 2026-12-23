from at_queue.core.at_component import ATComponent
from at_queue.utils.decorators import component_method

from at_ontology_repertory_grids.apps.repertory_grids import service
from at_ontology_structure.apps.course_structure.auth import (
    verify_token_with_component,
)


class ATOntologyRepertoryGrids(ATComponent):
    async def _resolve_user_id(self, auth_token: str | None) -> int | None:
        if not auth_token:
            return None
        return await verify_token_with_component(self, auth_token)

    @component_method
    async def list_ontology_models(self, auth_token: str = None) -> list[dict]:
        await self._resolve_user_id(auth_token)
        return await service.list_models_data()

    @component_method
    async def list_ontologies(
        self, model_names: list[str] = None, auth_token: str = None
    ) -> dict:
        user_id = await self._resolve_user_id(auth_token)
        return await service.list_ontologies_data(user_id, model_names=model_names)

    @component_method
    async def get_course_structure(
        self, ontology_id: str, auth_token: str = None
    ) -> list[dict]:
        user_id = await self._resolve_user_id(auth_token)
        data = await service.get_ontology_tree(ontology_id, user_id)
        return data["tree"]

    @component_method
    async def list_grids(
        self, ontology_id: str, auth_token: str = None
    ) -> list[dict]:
        user_id = await self._resolve_user_id(auth_token)
        return await service.list_grids(ontology_id, user_id)

    @component_method
    async def get_grid(
        self, ontology_id: str, grid_id: str, auth_token: str = None
    ) -> dict:
        user_id = await self._resolve_user_id(auth_token)
        return await service.get_grid(ontology_id, grid_id, user_id)

    @component_method
    async def create_grid(
        self, ontology_id: str, data: dict, auth_token: str = None
    ) -> dict:
        user_id = await self._resolve_user_id(auth_token)
        return await service.create_grid(ontology_id, data, user_id)

    @component_method
    async def delete_grid(
        self, ontology_id: str, grid_id: str, auth_token: str = None
    ) -> None:
        user_id = await self._resolve_user_id(auth_token)
        await service.delete_grid(ontology_id, grid_id, user_id)

    @component_method
    async def list_constructs(self, auth_token: str = None) -> list[dict]:
        await self._resolve_user_id(auth_token)
        return await service.list_constructs()

    @component_method
    async def get_construct(
        self, construct_id: str, auth_token: str = None
    ) -> dict:
        await self._resolve_user_id(auth_token)
        return await service.get_construct(construct_id)

    @component_method
    async def create_construct(
        self,
        data: dict,
        auth_token: str = None,
    ) -> dict:
        await self._resolve_user_id(auth_token)
        return await service.create_construct(data)

    @component_method
    async def update_construct(
        self,
        construct_id: str,
        data: dict,
        auth_token: str = None,
    ) -> dict:
        await self._resolve_user_id(auth_token)
        return await service.update_construct(construct_id, data)

    @component_method
    async def delete_construct(
        self,
        construct_id: str,
        auth_token: str = None,
    ) -> None:
        await self._resolve_user_id(auth_token)
        await service.delete_construct(construct_id)

    @component_method
    async def save_scores(
        self,
        ontology_id: str,
        grid_id: str,
        data: dict,
        auth_token: str = None,
    ) -> list[dict]:
        user_id = await self._resolve_user_id(auth_token)
        return await service.save_scores(ontology_id, grid_id, data, user_id)

    @component_method
    async def generate_links(
        self,
        ontology_id: str,
        grid_id: str,
        data: dict | None = None,
        auth_token: str = None,
    ) -> dict:
        user_id = await self._resolve_user_id(auth_token)
        return await service.generate_grid_links(
            ontology_id, grid_id, user_id, data=data
        )

    @component_method
    async def get_generated_links(
        self, ontology_id: str, grid_id: str, auth_token: str = None
    ) -> list[dict]:
        user_id = await self._resolve_user_id(auth_token)
        return await service.get_generated_links(ontology_id, grid_id, user_id)
