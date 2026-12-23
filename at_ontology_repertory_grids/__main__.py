import asyncio
import logging
import os
from typing import Tuple

from at_queue.core.session import ConnectionParameters
from django.core import management
from uvicorn import Config
from uvicorn import Server

from at_ontology_repertory_grids.absolute.django_init import args
from at_ontology_repertory_grids.absolute.django_init import django_application
from at_ontology_repertory_grids.core.component import ATOntologyRepertoryGrids

logger = logging.getLogger(__name__)

CONNECTION_KEYS = ("url", "host", "port", "login", "password", "virtualhost", "ssl")


def get_component(args: dict | None = None) -> Tuple[ATOntologyRepertoryGrids, dict]:
    args = dict(args or globals()["args"])
    connection_parameters = ConnectionParameters(
        **{key: args[key] for key in CONNECTION_KEYS if key in args}
    )

    try:
        if not os.path.exists("/var/run/at_ontology_repertory_grids/"):
            os.makedirs("/var/run/at_ontology_repertory_grids/")

        with open("/var/run/at_ontology_repertory_grids/pidfile.pid", "w") as f:
            f.write(str(os.getpid()))
    except PermissionError:
        pass

    return ATOntologyRepertoryGrids(connection_parameters), args


async def main_with_django(args: dict | None = None):
    component, args = get_component(args=args)
    server_host = args.pop("server_host", "localhost")
    server_port = args.pop("server_port", 8000)
    component_task: asyncio.Task | None = None

    async def app(scope, receive, send):
        nonlocal component_task
        if scope["type"] == "lifespan":
            while True:
                message = await receive()
                if message["type"] == "lifespan.startup":
                    try:
                        logging.basicConfig(level=logging.INFO)
                        await component.initialize()
                        await component.register()
                        component_task = asyncio.create_task(component.start())
                    except Exception as exc:
                        await send({"type": "lifespan.startup.failed", "message": str(exc)})
                        return
                    await send({"type": "lifespan.startup.complete"})
                elif message["type"] == "lifespan.shutdown":
                    if component_task is not None:
                        component_task.cancel()
                        try:
                            await component_task
                        except asyncio.CancelledError:
                            pass
                    await send({"type": "lifespan.shutdown.complete"})
                    break
        else:
            scope["components"] = {"ATOntologyRepertoryGrids": component}
            await django_application(scope, receive, send)

    config = Config(
        app=app,
        host=server_host,
        port=server_port,
        lifespan="on",
    )
    server = Server(config=config)
    await server.serve()


if __name__ == "__main__":
    management.call_command("migrate", database="default", interactive=False)
    management.call_command("migrate", database="ontology", interactive=False)
    management.call_command(
        "migrate", "course_structure", database="structure", interactive=False
    )
    try:
        management.call_command("createsuperuser", "--no-input")
    except management.base.CommandError:
        pass
    from at_ontology_repertory_grids.core.startup import prepare_environment

    prepare_environment()
    asyncio.run(main_with_django(args=args))
