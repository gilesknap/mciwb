"""
Launch and control a Minecraft server in a Podman container.

This is what ``mciwb start`` and ``mciwb stop`` use:
:class:`~mciwb.MinecraftServer` creates, starts, stops and removes the
container, and the constants here are the defaults of those commands.

mciwb talks to the Podman service over its REST API socket, see
:func:`~mciwb.server.container_host` for how the socket is found.
"""

import os
import shutil
from pathlib import Path
from time import monotonic, sleep
from typing import Any

from podman import PodmanClient
from podman.domain.containers import Container
from rcon.exceptions import WrongPassword

from mciwb.geometry import Vec3
from mciwb.logging import log
from mciwb.threads import Client

#: The address of a server that runs on this machine, and the default server
#: of :class:`~mciwb.Iwb`.
HOST = "localhost"

#: The default folder for backups of the server's world, ``~/mciwb-backups``.
backup_folder_default = Path.home() / "mciwb-backups"
#: The default name of the server's container.
server_name = "mciwb-server"
#: The default folder for the server's files, ``~/mciwb-server``. The world
#: is in its ``world`` subfolder.
default_server_folder = Path.home() / server_name

#: The Minecraft Java Edition release that mciwb servers run. Keep this in
#: step with :data:`mciwb.item.MINECRAFT_VERSION`, the release that
#: :class:`~mciwb.item.Item` is generated from.
MINECRAFT_VERSION = "26.3"
#: The itzg/minecraft-server image, pinned for reproducibility. Minecraft 26.x
#: needs Java 25, hence the java25 variant.
SERVER_IMAGE = "docker.io/itzg/minecraft-server:2026.10.0-java25"

# the socket of a rootful podman service, used when there is no rootless one
ROOTFUL_SOCKET = Path("/run/podman/podman.sock")
# the uid and gid that the itzg/minecraft-server image runs the server as
IMAGE_UID = 1000

# container states that mean the server may still come up
STARTING_STATES = ("configured", "created", "initialized", "running", "restarting")

#: The default RCON password. Anyone who can reach the RCON port can run
#: commands with it, so choose another for a server that others can reach.
def_pass = "default_pass"
#: The environment variable that holds the RCON password.
PASSWORD_ENV = "MCIWB_PASSWORD"
#: The default RCON port. The game port, which players connect to, is one
#: higher: 20101.
def_port = 20100
#: The default world preset, which gives Minecraft's normal terrain.
def_world_type = "normal"
# seconds to wait for a server to save and shut down before it is killed
stop_timeout = 60


def default_password() -> str:
    """
    The RCON password to use when none is given.

    Returns:
        The value of the ``MCIWB_PASSWORD`` environment variable, or
        :data:`~mciwb.server.def_pass` if that is unset or empty.
    """
    return os.environ.get(PASSWORD_ENV) or def_pass


class PodmanNotAvailableError(RuntimeError):
    """
    No Podman service is reachable to run the Minecraft server in.

    Raised by :func:`~mciwb.server.container_host` and
    :func:`~mciwb.server.podman_client`, and so by
    :meth:`~mciwb.MinecraftServer.create` and
    :meth:`~mciwb.MinecraftServer.stop_named`. The message says where the
    socket was looked for and how to start the service
    (``systemctl --user enable --now podman.socket``).
    """


def container_host() -> str:
    """
    Find the URL of the Podman service socket.

    In order of preference:

    - the ``CONTAINER_HOST`` environment variable, used as it is
    - the rootless socket ``$XDG_RUNTIME_DIR/podman/podman.sock``
    - the rootful socket ``/run/podman/podman.sock``

    Returns:
        The URL, for example ``unix:///run/user/1000/podman/podman.sock``.
        Nothing is connected to yet, so the service may still not respond.

    Raises:
        ~mciwb.server.PodmanNotAvailableError: If ``CONTAINER_HOST`` is not
            set and neither socket exists.
    """
    host = os.environ.get("CONTAINER_HOST")
    if host:
        return host

    sockets = []
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR")
    if runtime_dir:
        sockets.append(Path(runtime_dir) / "podman" / "podman.sock")
    sockets.append(ROOTFUL_SOCKET)

    for socket in sockets:
        if socket.is_socket():
            return f"unix://{socket}"

    raise PodmanNotAvailableError(
        "No Podman socket found (looked for CONTAINER_HOST, then "
        f"{', '.join(str(s) for s in sockets)}).\n"
        "Start the Podman service with:\n"
        "    systemctl --user enable --now podman.socket"
    )


def podman_client() -> PodmanClient:
    """
    Connect to the Podman service and check that it responds.

    The service is found with :func:`~mciwb.server.container_host`.

    Returns:
        A connected ``podman.PodmanClient``. Close it when finished, most
        easily by using it as a context manager.

    Raises:
        ~mciwb.server.PodmanNotAvailableError: If no socket is found, or
            the service does not respond.

    Example::

        from mciwb.server import podman_client

        with podman_client() as client:
            print([c.name for c in client.containers.list(all=True)])
    """
    url = container_host()
    client = PodmanClient(base_url=url)
    try:
        client.ping()
    except Exception as e:
        client.close()
        raise PodmanNotAvailableError(
            f"Podman service at {url} is not responding ({e}).\n"
            "Start the Podman service with:\n"
            "    systemctl --user enable --now podman.socket"
        ) from e
    return client


def _is_rootless(client: PodmanClient) -> bool:
    return bool(client.info()["host"]["security"]["rootless"])


class MinecraftServer:
    """
    A Minecraft server in a Podman container on this machine.

    Making a ``MinecraftServer`` only records the settings. Call
    :meth:`~mciwb.MinecraftServer.create` to start the container (or to
    adopt one of the same name that already exists). This is what
    ``mciwb start`` does.

    The server runs the image :data:`~mciwb.server.SERVER_IMAGE` in creative
    mode with seed 0 and no spawn protection, and keeps ticking when no
    players are online. Its
    files, including the world, are in *server_folder* and belong to the
    current user.

    Args:
        name: The name of the server's container.
        rcon: The RCON port of the server. The game port, which players
            connect to, is ``rcon + 1``.
        password: The RCON password of the server.
        server_folder: The folder to store the server's files in. It is
            created if it does not exist.
        world_type: The type of world to create: a world preset such as
            ``"normal"`` or ``"flat"``. Only used when the folder has no
            world yet.
        keep: Keep the server running: the container has the ``always``
            restart policy, so ``podman-restart.service`` restarts it after
            a reboot, and :meth:`~mciwb.MinecraftServer.remove` does nothing
            unless forced.
        test: Run the server in test mode: a flat world without structures
            or mobs. *server_folder* is deleted, and so the world is made
            afresh, each time :meth:`~mciwb.MinecraftServer.create` makes a
            new container.
        version: The Minecraft Java Edition release to run. Note that an
            existing world is upgraded if it is opened with a newer release.

    Example::

        from pathlib import Path

        from mciwb import MinecraftServer

        folder = Path.home() / "flat-server"
        server = MinecraftServer("flat-server", 20200, "secret", folder, "flat")
        server.create()  # players join on port 20201

        # later, from any process: stop the server and remove its container
        MinecraftServer.stop_named("flat-server")
    """

    def __init__(
        self,
        name: str,
        rcon: int,
        password: str,
        server_folder: Path,
        world_type: str,
        keep: bool = True,
        test: bool = False,
        version: str = MINECRAFT_VERSION,
    ) -> None:
        #: The RCON port. If ``create`` adopts an existing container, this
        #: and ``port``, ``password``, ``version`` and ``server_folder``
        #: change to that container's settings.
        self.rcon = rcon
        #: The game port that players connect to, which is ``rcon + 1``.
        self.port = rcon + 1
        #: The name of the server's container.
        self.name = name
        #: The RCON password.
        self.password = password
        #: The folder that holds the server's files.
        self.server_folder = server_folder
        #: The world folder, which is ``server_folder / "world"``.
        self.world = self.server_folder / "world"
        #: The world preset for a new world.
        self.world_type = world_type
        #: The Podman container, or None until ``create`` has run.
        self.container: Container | None = None
        #: True if the container restarts by itself and ``remove`` needs
        #: *force*.
        self.keep = keep
        #: True for a test mode server.
        self.test = test
        #: The Minecraft Java Edition release that the server runs.
        self.version = version

    # how long to wait for a server to start: a new world or a world upgrade
    # to a new Minecraft release can take minutes
    start_timeout = 300.0

    def _logs_tail(self, lines: int = 50) -> str:
        assert isinstance(self.container, Container)
        logs = self.container.logs(tail=lines)
        if not isinstance(logs, bytes):
            # without stream=True podman returns an iterator of log lines
            logs = b"".join(logs)
        return logs.decode("utf-8", errors="replace")

    def wait_server(self):
        """
        Wait until the server is ready to accept RCON connections.

        RCON is the last part of the server to come up, so the server is
        then ready for players too. A wrong RCON password raises
        ``rcon.exceptions.WrongPassword`` at once. The container must exist
        (see :meth:`~mciwb.MinecraftServer.create`).

        Raises:
            RuntimeError: If the container stops, or the server does not
                accept connections within 300 seconds (the class attribute
                ``start_timeout``: a new world, or a world upgrade, can take
                minutes). The error includes the end of the server log.
        """
        assert isinstance(self.container, Container)

        log.info("waiting for server to come online ...")
        deadline = monotonic() + self.start_timeout
        while True:
            self.container.reload()
            if self.container.status not in STARTING_STATES:
                raise RuntimeError(
                    f"minecraft server {self.name} failed to start "
                    f"(status {self.container.status})\n\n{self._logs_tail()}"
                )

            # RCON is the last thing to come up, so wait until it connects
            client = Client(HOST, self.rcon, passwd=self.password, timeout=10)
            try:
                client.connect(True)
                break
            except WrongPassword:
                raise
            except Exception as e:
                # e.g. refused, or reset by the port forwarder until RCON listens
                log.debug(f"waiting for RCON: {e!r}")
            finally:
                client.close()

            if monotonic() > deadline:
                raise RuntimeError(
                    f"Timeout starting minecraft server {self.name}\n\n"
                    f"{self._logs_tail()}"
                )
            sleep(2)

        log.info(f"Server {self.name} is online on port {self.port}")

    def stop(self):
        """
        Stop the Minecraft server, leaving its container in place.

        The server gets 60 seconds to save the world and shut down before
        it is killed. A server that is already stopped is left alone. Start
        it again with :meth:`~mciwb.MinecraftServer.start`. The container
        must exist (see :meth:`~mciwb.MinecraftServer.create`).
        """
        assert isinstance(self.container, Container)
        log.info(f"Stopping Minecraft Server {self.name} ...")
        # allow time for the server to save the world before it is killed
        # (ignore a container that is already stopped)
        self.container.stop(timeout=stop_timeout, ignore=True)
        self.container.wait()

        log.info(f"Stopped Minecraft Server {self.name} ...")

    def start(self):
        """
        Start the stopped container of the server and wait until it is ready.

        The container must exist: use
        :meth:`~mciwb.MinecraftServer.create` to make it.

        Raises:
            RuntimeError: If the server fails to start, see
                :meth:`~mciwb.MinecraftServer.wait_server`.
        """
        assert isinstance(self.container, Container)
        log.info(f"Starting Minecraft Server {self.name} on port {self.port}...")
        self.container.start()
        self.wait_server()
        log.info(f"Started Minecraft Server {self.name} ...")

    def remove(self, force=False):
        """
        Stop the server and remove its container.

        This does nothing for a server made with *keep* set, unless *force*
        is True, and nothing if there is no container. The server folder,
        with the world, is never deleted.

        Args:
            force: Remove the container even if the server was made with
                *keep* set.
        """
        if self.container and (not self.keep or force):
            log.info(f"Removing Minecraft Server {self.name} ...")
            self.stop()
            self.container.remove()  # noqa

    def create(self, force: bool = False) -> None:
        """
        Spin up a Minecraft server in a container, and wait until it is ready.

        A new world is created if the server folder has none. A new server
        also gets a few settings over RCON: the chunk at the world origin is
        kept loaded, and the world spawn is set to (632, 73, -1658), a good
        place to start in the seed 0 world. A test mode server gets
        different ones: the blocks from -48 to 47 in x and z are kept loaded
        and mobs do not spawn, and its world spawn is not set.

        If a container of this name already exists it is reused (and started
        if it is stopped) with the settings that it was created with: this
        object's port, password, version and folder change to match, with a
        warning. Use *force*, or ``mciwb stop``, to recreate it with new
        settings.

        Args:
            force: Remove a container of this name that already exists, and
                make a new one. The world in the server folder is kept
                (except in test mode).

        Raises:
            ~mciwb.server.PodmanNotAvailableError: If no Podman service is
                reachable.
            RuntimeError: If the server fails to start, see
                :meth:`~mciwb.MinecraftServer.wait_server`.
        """
        with podman_client() as client:
            if client.containers.exists(self.name):
                container = client.containers.get(self.name)
                self.container = container
                if force:
                    self.remove(force=True)
                else:
                    self._reuse_settings(container)
                    if container.status == "running":
                        log.info(
                            f"Minecraft Server '{self.name}' "
                            f"already running on port {self.port}"
                        )
                        # it may still be booting, e.g. just after a reboot
                        self.wait_server()
                    else:
                        self.start()
                    return

            self._run(client)

        self.wait_server()

        self._settings()

    def _reuse_settings(self, container: Container) -> None:
        """
        Adopt the RCON port and password of an existing container, warning
        about any settings that differ from those requested
        """
        env = dict(
            e.split("=", 1) for e in container.attrs.get("Config", {}).get("Env") or []
        )
        mounts = container.attrs.get("Mounts") or []
        data = [m.get("Source") for m in mounts if m.get("Destination") == "/data"]

        ignored = []
        rcon = env.get("RCON_PORT")
        if rcon and int(rcon) != self.rcon:
            ignored.append(f"port {self.rcon} (using {rcon})")
            self.rcon = int(rcon)
            self.port = self.rcon + 1
        password = env.get("RCON_PASSWORD")
        if password and password != self.password:
            ignored.append("password (using the existing one)")
            self.password = password
        version = env.get("VERSION")
        if version and version != self.version:
            ignored.append(f"minecraft version {self.version} (using {version})")
            self.version = version
        if data and data[0] and Path(data[0]) != Path(self.server_folder).resolve():
            ignored.append(f"folder {self.server_folder} (using {data[0]})")
            self.server_folder = Path(data[0])
            self.world = self.server_folder / "world"

        if ignored:
            log.warning(
                f"Minecraft Server '{self.name}' already exists, so its settings "
                f"are reused, ignoring: {'; '.join(ignored)}. "
                f"Run 'mciwb stop --server-name {self.name}' first to "
                "recreate it with new settings."
            )

    def _run(self, client: PodmanClient) -> None:
        """
        Create and start the server container
        """
        log.info(f"Launching Minecraft Server '{self.name}' on port {self.port} ...")

        env = {
            "EULA": "TRUE",
            "VERSION": self.version,
            "SERVER_PORT": self.port,
            "RCON_PORT": self.rcon,
            "ENABLE_RCON": "true",
            "RCON_PASSWORD": self.password,
            "SEED": 0,
            "LEVEL_TYPE": self.world_type,
            "MODE": "creative",
            "SPAWN_PROTECTION": 0,
            # keep ticking with no players online so that scripted builds
            # behave (e.g. falling blocks, flowing water) and the items
            # dropped by get_block fall out of the world
            "PAUSE_WHEN_EMPTY_SECONDS": 0,
        }

        # files in the server folder must belong to the current user, so that
        # they can be backed up, restored and deleted without root
        if _is_rootless(client):
            # map the current user to the uid that the image runs the server
            # as (the image's default UID and GID)
            # (the equivalent of --userns=keep-id:uid=1000,gid=1000)
            keep_id = {"nsmode": "keep-id", "value": f"uid={IMAGE_UID},gid={IMAGE_UID}"}
            userns: dict[str, Any] = {"userns_mode": keep_id}
        else:
            # no user namespace: ask the image to run the server as the
            # current user
            userns = {}
            env["UID"] = os.getuid()
            env["GID"] = os.getgid()

        if self.test:
            env.update(
                {
                    "GENERATE_STRUCTURES": "false",
                    "VIEW_DISTANCE": "5",
                    "LEVEL_TYPE": "flat",
                    "FORCE_WORLD_COPY": "TRUE",
                }
            )

            # offline mode disables OPS so dont use it if we are keeping the server
            # for local testing. But normally for running CI we want this option.
            if not self.keep:
                env["ONLINE_MODE"] = "FALSE"

        if not self.server_folder.exists():
            self.server_folder.mkdir(parents=True)
        elif self.test:
            shutil.rmtree(self.server_folder)
            self.server_folder.mkdir(parents=True)

        container = client.containers.run(
            SERVER_IMAGE,
            detach=True,
            # the podman API only accepts string values
            environment={k: str(v) for k, v in env.items()},
            ports={f"{self.rcon}/tcp": self.rcon, f"{self.port}/tcp": self.port},
            restart_policy={"Name": "always" if self.keep else "no"},
            volumes={
                str(self.server_folder): {"bind": "/data", "mode": "rw"},
            },
            name=self.name,
            # let the server use the bind mounts on SELinux hosts
            security_opt=["disable"],
            **userns,
        )

        assert isinstance(container, Container)
        self.container = container

    def _settings(self):
        """
        Some default settings for the server that this class creates
        """
        with Client(HOST, self.rcon, passwd=self.password) as client:
            if self.test:
                # keep the chunks around the world origin loaded, so that the
                # system tests can build there with no players online
                client.forceload.add((-48, -48), (47, 47))
                # the spawn-animals/monsters/npcs server properties no longer
                # exist, this game rule controls natural mob spawning instead
                client.gamerule("spawn_mobs", False)
            else:
                # keep the chunk at the world origin loaded
                client.forceload.add((0, 0), (0, 0))
                # a nice starting point for the tutorials in seed 0 world
                client.setworldspawn(Vec3(632, 73, -1658))

    @classmethod
    def stop_named(cls, name: str):
        """
        Stop a Minecraft server by name, and remove its container.

        This is what ``mciwb stop`` does. The container is removed whether
        or not the server was made with *keep* set. The server folder, with
        the world, is not touched, so ``mciwb start`` (or
        :meth:`~mciwb.MinecraftServer.create`) with the same folder brings
        the same world back. If there is no such container, a warning is
        logged and nothing else happens.

        Args:
            name: The name of the server's container.

        Raises:
            ~mciwb.server.PodmanNotAvailableError: If no Podman service is
                reachable.
        """
        with podman_client() as client:
            if not client.containers.exists(name):
                log.warning(f"Minecraft Server '{name}' not found")
                return
            container = client.containers.get(name)
            log.info(f"Stopping Minecraft Server {name} ...")
            container.stop(timeout=stop_timeout, ignore=True)
            container.wait()
            container.remove()
