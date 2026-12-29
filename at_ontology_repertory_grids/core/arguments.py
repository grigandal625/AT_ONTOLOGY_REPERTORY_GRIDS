import argparse
import os
import sys


def get_call_command_index(argv: list[str] | None = None) -> int | None:
    argv = sys.argv if argv is None else argv
    for index, value in enumerate(argv[1:], start=1):
        if value == "call_command":
            return index
    return None


def get_args(argv: list[str] | None = None) -> dict:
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
    # DB_ENGINE
    parser.add_argument(
        "-db",
        "--db-engine",
        dest="db_engine",
        help="Database engine",
        required=False,
        default=os.getenv("DB_ENGINE", "sqlite"),
        choices=["postgres", "sqlite"],
    )
    # DB_NAME
    parser.add_argument(
        "-dbname",
        "--db-name",
        dest="db_name",
        help="Database name (or database path for sqlite engine)",
        required=False,
        default=os.getenv("DB_NAME", "at_ontology_repertory_grids"),
    )
    # DB_USER
    parser.add_argument(
        "-dbuser",
        "--db-user",
        dest="db_user",
        help="Database user",
        required=False,
        default=os.getenv("DB_USER", "at_ontology_repertory_grids"),
    )
    # DB_PASSWORD
    parser.add_argument(
        "-dbpass",
        "--db-password",
        dest="db_password",
        help="Database password",
        required=False,
        default=os.getenv("DB_PASS", None),
    )
    # DB_HOST
    parser.add_argument(
        "-dbh",
        "--db-host",
        dest="db_host",
        help="Database host",
        required=False,
        default=os.getenv("DB_HOST", "postgres"),
    )
    # DB_PORT
    parser.add_argument(
        "-dbpt",
        "--db-port",
        dest="db_port",
        help="Database port",
        required=False,
        default=int(os.getenv("DB_PORT", 5432)),
        type=int,
    )
    return vars(parser.parse_args(argv))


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
    "db_engine": "DB_ENGINE",
    "db_host": "DB_HOST",
    "db_port": "DB_PORT",
    "db_name": "DB_NAME",
    "db_user": "DB_USER",
    "db_password": "DB_PASS",
}
