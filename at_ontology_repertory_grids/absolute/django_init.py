import os
import sys

import django
import dotenv
from django.core.asgi import get_asgi_application

from at_ontology_repertory_grids.core.arguments import ARGS_TO_ENV_MAPPING
from at_ontology_repertory_grids.core.arguments import get_args

dotenv.load_dotenv()

args = {} if len(sys.argv) > 1 and sys.argv[1] == "call_command" else get_args()
for arg_name, arg_value in args.items():
    env_name = ARGS_TO_ENV_MAPPING.get(arg_name)
    if env_name and arg_value is not None:
        os.environ[env_name] = str(arg_value)

os.environ.setdefault(
    "DJANGO_SETTINGS_MODULE", "at_ontology_repertory_grids.base_server.settings"
)
django.setup()

django_application = get_asgi_application()
