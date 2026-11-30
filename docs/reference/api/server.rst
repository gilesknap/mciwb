Server and backups
==================

.. automodule:: mciwb.server
    :no-members:

.. py:currentmodule:: None

.. autosummary::
    :nosignatures:

    ~mciwb.MinecraftServer
    ~mciwb.Backup
    ~mciwb.server.podman_client
    ~mciwb.server.container_host

The server
----------

.. autoclass:: mciwb.MinecraftServer
    :members:

Backups
-------

.. automodule:: mciwb.backup
    :no-members:

.. autoclass:: mciwb.Backup
    :members:

Podman
------

.. autofunction:: mciwb.server.podman_client

.. autofunction:: mciwb.server.container_host

.. autoexception:: mciwb.server.PodmanNotAvailableError

Defaults
--------

.. autodata:: mciwb.server.HOST

.. autodata:: mciwb.server.def_port

.. autodata:: mciwb.server.def_pass

.. autodata:: mciwb.server.PASSWORD_ENV

.. autofunction:: mciwb.server.default_password

.. autodata:: mciwb.server.def_world_type

.. autodata:: mciwb.server.server_name

.. autodata:: mciwb.server.MINECRAFT_VERSION

.. autodata:: mciwb.server.SERVER_IMAGE

.. autodata:: mciwb.server.default_server_folder
    :no-value:

.. autodata:: mciwb.server.backup_folder_default
    :no-value:
