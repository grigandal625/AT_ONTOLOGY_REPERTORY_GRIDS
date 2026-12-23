import argparse
import os


def get_args() -> dict:
    parser = argparse.ArgumentParser(
        prog="at-ontology-repertory-grids",
        description="Base server for at-ontology-repertory-grids",
    )
    parser.add_argument(
        "-u",
        "--url",
        help="RabbitMQ URL to connect",
        required=False,
        default=os.getenv("RABBITMQ_URL", None),
    )
    parser.add_argument(
        "-H",
        "--host",
        help="RabbitMQ host to connect",
        required=False,
        default=os.getenv("RABBITMQ_HOST", "localhost"),
    )
    parser.add_argument(
        "-p",
        "--port",
        help="RabbitMQ port to connect",
        required=False,
        default=int(os.getenv("RABBITMQ_PORT", "5672")),
        type=int,
    )
    parser.add_argument(
        "-L",
        "--login",
        "-U",
        "--user",
        "--user-name",
        "--username",
        "--user_name",
        dest="login",
        help="RabbitMQ login to connect",
        required=False,
        default=os.getenv("RABBITMQ_LOGIN", "guest"),
    )
    parser.add_argument(
        "-P",
        "--password",
        help="RabbitMQ password to connect",
        required=False,
        default=os.getenv("RABBITMQ_PASSWORD", "guest"),
    )
    parser.add_argument(
        "-v",
        "--virtualhost",
        "--virtual-host",
        "--virtual_host",
        dest="virtualhost",
        help="RabbitMQ virtual host to connect",
        required=False,
        default=os.getenv("RABBITMQ_VHOST", "/"),
    )
    parser.add_argument(
        "--ssl",
        dest="ssl",
        action="store_true",
        help="Use SSL for RabbitMQ connection",
        required=False,
        default=os.getenv("RABBITMQ_SSL", "false").lower() in ("1", "true", "yes"),
    )
    parser.add_argument(
        "-sh",
        "--server-host",
        dest="server_host",
        help="Server host",
        required=False,
        default=os.getenv("AT_ONTOLOGY_REPERTORY_GRIDS_HOST", "localhost"),
    )
    parser.add_argument(
        "-sp",
        "--server-port",
        dest="server_port",
        help="Server port",
        required=False,
        default=int(os.getenv("AT_ONTOLOGY_REPERTORY_GRIDS_PORT", "8000")),
        type=int,
    )
    return vars(parser.parse_args())


ARGS_TO_ENV_MAPPING = {
    "url": "RABBITMQ_URL",
    "host": "RABBITMQ_HOST",
    "port": "RABBITMQ_PORT",
    "login": "RABBITMQ_LOGIN",
    "password": "RABBITMQ_PASSWORD",
    "virtualhost": "RABBITMQ_VHOST",
    "ssl": "RABBITMQ_SSL",
    "server_host": "AT_ONTOLOGY_REPERTORY_GRIDS_HOST",
    "server_port": "AT_ONTOLOGY_REPERTORY_GRIDS_PORT",
}
