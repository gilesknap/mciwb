Builders
========

.. automodule:: mciwb.builders
    :no-members:

.. py:currentmodule:: None

.. toctree::
    :hidden:
    :maxdepth: 1

    builders/placer
    builders/roofs
    builders/arches
    builders/paths
    builders/terrain
    builders/blockstate
    builders/schematic

:doc:`Placing blocks <builders/placer>`

.. autosummary::
    :nosignatures:

    ~mciwb.builders.Placer
    ~mciwb.builders.BuildError

:doc:`Roofs <builders/roofs>`

.. autosummary::
    :nosignatures:

    ~mciwb.builders.gable_roof
    ~mciwb.builders.hip_roof
    ~mciwb.builders.flat_roof

:doc:`Arches and columns <builders/arches>`

.. autosummary::
    :nosignatures:

    ~mciwb.builders.arch
    ~mciwb.builders.arch_profile
    ~mciwb.builders.column

:doc:`Stairways and roads <builders/paths>`

.. autosummary::
    :nosignatures:

    ~mciwb.builders.stairway
    ~mciwb.builders.road
    ~mciwb.builders.trace_path
    ~mciwb.builders.PathStep

:doc:`Terrain and foundations <builders/terrain>`

.. autosummary::
    :nosignatures:

    ~mciwb.builders.foundation
    ~mciwb.builders.ground_height
    ~mciwb.builders.ground_heights
    ~mciwb.builders.Heightmap

:doc:`Block states <builders/blockstate>`

:data:`~mciwb.builders.Block` is the type of every argument that takes a
block.

.. autosummary::
    :nosignatures:

    ~mciwb.builders.BlockState
    ~mciwb.builders.facing_name
    ~mciwb.builders.stair_shapes
    ~mciwb.builders.slab_of
    ~mciwb.builders.full_block_of

:doc:`Schematics <builders/schematic>`

:data:`~mciwb.builders.DATA_VERSION` is the Minecraft data version written
in saved schematics.

.. autosummary::
    :nosignatures:

    ~mciwb.builders.Schematic
