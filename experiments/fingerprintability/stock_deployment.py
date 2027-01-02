"""Shared stock-fixture lifecycle for Configuration C."""
from fingerprint_runner import archive, docker

PORTS = {"nginx-control": 80, "apache-control": 80, "snare": 8000, "extended": 8000,
         "opencanary": 8000}
CONTROLS = ("nginx-control", "apache-control")


def start_stock(output, compose):
    for label, args in (
        ("controls-start", ("up", "-d", "--wait", *CONTROLS)),
        ("clone", ("run", "--rm", "--no-deps", "fixture-clone")),
        ("deployment-start", ("up", "-d", "--wait", "--wait-timeout", "60", *PORTS)),
    ):
        result = docker(*compose, *args, check=False)
        archive(output, label, result)
        result.check_returncode()


def restart_stock(compose):
    docker(*compose, "restart", *CONTROLS)
    for site in ("snare", "extended", "opencanary"):
        docker(*compose, "exec", "-T", site, "python", "-c",
               "from urllib.request import urlopen; urlopen('http://localhost:9000/restart', b'', timeout=30)")
