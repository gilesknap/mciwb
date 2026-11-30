"""Configuration file for the Sphinx documentation builder.

This file only contains a selection of the most common options. For a full
list see the documentation:
https://www.sphinx-doc.org/en/master/usage/configuration.html
"""

import importlib
import inspect
import pkgutil
import re
import sys
from pathlib import Path
from subprocess import check_output
from typing import get_type_hints

import requests
import typer
from sphinx.application import Sphinx
from sphinx.errors import ExtensionError
from typer.cli import get_docs_for_click

import mciwb
import mciwb.imports
from mciwb.__main__ import cli

# -- General configuration ------------------------------------------------

# General information about the project.
project = "mciwb"

# The full version, including alpha/beta/rc tags.
release = mciwb.__version__

# The short X.Y version.
if "+" in release:
    # Not on a tag, use branch name
    root = Path(__file__).absolute().parent.parent
    git_branch = check_output("git branch --show-current".split(), cwd=root)
    version = git_branch.decode().strip()
else:
    version = release

extensions = [
    # Use this for generating API docs
    "sphinx.ext.autodoc",
    # and making summary tables at the top of API docs
    "sphinx.ext.autosummary",
    # This can parse google style docstrings
    "sphinx.ext.napoleon",
    # For linking to external sphinx documentation
    "sphinx.ext.intersphinx",
    # Add links to source code in API docs
    "sphinx.ext.viewcode",
    # Add a copy button to each code block
    "sphinx_copybutton",
    # For the card element
    "sphinx_design",
    # So we can write markdown files
    "myst_parser",
]

# So we can use the ::: syntax
myst_enable_extensions = ["colon_fence"]

# If true, Sphinx will warn about all references where the target cannot
# be found.
nitpicky = True

# The class docstring documents the constructor: __init__ has no docstring
autoclass_content = "class"

# Order the members by the order they appear in the source code
autodoc_member_order = "bysource"

# Don't inherit docstrings from baseclasses
autodoc_inherit_docstrings = False

# Keep signatures short: types go in the parameter list below the signature
# (taken from the annotations, for the parameters that the docstring
# describes), and defaults are shown as they are written in the source
autodoc_typehints = "description"
autodoc_typehints_description_target = "documented_params"
autodoc_preserve_defaults = True

# Show Vec3, not mcwb.types.Vec3, for the types in signatures and fields
python_use_unqualified_type_names = True

# Google style docstrings: the return type comes from the annotation
napoleon_use_rtype = False

# The name of a reST role (builtin or Sphinx extension) to use as the default
# role, that is, for text marked up `like this`
default_role = "any"

# Curly quotes and ellipses, but leave -- alone: it starts command options
smartquotes_action = "qe"

# The master toctree document.
master_doc = "index"

# List of patterns, relative to source directory, that match files and
# directories to ignore when looking for source files.
# These patterns also affect html_static_path and html_extra_path
# reference/_cli.md is generated below and included by reference/cli.md
exclude_patterns = ["_build", "reference/_cli.md"]

# The name of the Pygments (syntax highlighting) style to use.
pygments_style = "sphinx"

# This means you can link things like `str` and `asyncio` to the relevant
# docs in the python documentation.
intersphinx_mapping = {
    "python": ("https://docs.python.org/3/", None),
    # Vec3, Item, Direction, Volume, polygon ... are documented by mcwb
    "mcwb": ("https://gilesknap.github.io/mcwb/main/", None),
    # the RCON client, FillMode and SetblockMode
    "mcipc": ("https://mcipc.readthedocs.io/en/latest/", None),
    # the types of mciwb.server
    "podman": ("https://podman-py.readthedocs.io/en/latest/", None),
    "numpy": ("https://numpy.org/doc/stable/", None),
    "PIL": ("https://pillow.readthedocs.io/en/stable/", None),
}

# Links the periodic linkcheck skips: localhost, and sites that refuse
# requests from CI runners (403/419) although they work in a browser
linkcheck_ignore = [
    r"http://localhost:\d+/",
    r"https://minecraft\.wiki/",
    r"https://news\.ycombinator\.com/",
    r"https://(educommunity|edusupport)\.minecraft\.net/",
]

# Set copy-button to ignore python and bash prompts
# https://sphinx-copybutton.readthedocs.io/en/latest/use.html#using-regexp-prompt-identifiers
copybutton_prompt_text = r">>> |\.\.\. |\$ |In \[\d*\]: | {2,5}\.\.\.: | {5,8}: "
copybutton_prompt_is_regexp = True

# -- Options for HTML output -------------------------------------------------

# The theme to use for HTML and HTML Help pages.  See the documentation for
# a list of builtin themes.
#
html_theme = "pydata_sphinx_theme"
github_repo = "mciwb"
github_user = "gilesknap"
switcher_json = f"https://{github_user}.github.io/{github_repo}/switcher.json"
switcher_exists = requests.get(switcher_json).ok
if not switcher_exists:
    print(
        "*** Can't read version switcher, is GitHub pages enabled? \n"
        "    Once Docs CI job has successfully run once, set the "
        "Github pages source branch to be 'gh-pages' at:\n"
        f"    https://github.com/{github_user}/{github_repo}/settings/pages",
        file=sys.stderr,
    )

# Theme options for pydata_sphinx_theme
# We don't check switcher because there are 3 possible states for a repo:
# 1. New project, docs are not published so there is no switcher
# 2. Existing project with latest copier template, switcher exists and works
# 3. Existing project with old copier template that makes broken switcher,
#    switcher exists but is broken
# Point 3 makes checking switcher difficult, because the updated copier template
# will fix the switcher at the end of the docs workflow, but never gets a chance
# to complete as the docs build warns and fails.
html_theme_options = {
    "logo": {
        "text": project,
    },
    "use_edit_page_button": True,
    "github_url": f"https://github.com/{github_user}/{github_repo}",
    "icon_links": [
        {
            "name": "PyPI",
            "url": f"https://pypi.org/project/{project}",
            "icon": "fas fa-cube",
        }
    ],
    "switcher": {
        "json_url": switcher_json,
        "version_match": version,
    },
    "check_switcher": False,
    "navbar_end": ["theme-switcher", "icon-links", "version-switcher"],
    "navigation_with_keys": False,
}

# A dictionary of values to pass into the template engine’s context for all pages
html_context = {
    "github_user": github_user,
    "github_repo": github_repo,
    "github_version": version,
    "doc_path": "docs",
}

# If true, "Created using Sphinx" is shown in the HTML footer. Default is True.
html_show_sphinx = False

# If true, "(C) Copyright ..." is shown in the HTML footer. Default is True.
html_show_copyright = False

# Logo
html_logo = "images/logo.png"
html_favicon = html_logo


# -- Generated reference pages -----------------------------------------------


def write_cli_reference(app: Sphinx) -> None:
    """Write reference/_cli.md, the Markdown that Typer makes from the CLI.

    This is what ``typer mciwb.__main__ utils docs`` writes, without its title:
    reference/cli.md has the title and includes this file.
    """
    command = typer.main.get_command(cli)
    docs = get_docs_for_click(obj=command, ctx=typer.Context(command), name="mciwb")
    # drop the first line, the title
    docs = docs.split("\n", 1)[1].strip()
    # default folders are shown under the home directory of whoever builds
    docs = docs.replace(str(Path.home()), "~")
    target = Path(app.srcdir) / "reference" / "_cli.md"
    text = docs + "\n"
    if not target.exists() or target.read_text() != text:
        target.write_text(text)


def check_imports_page(app: Sphinx) -> None:
    """Fail the build if reference/api/imports.rst has no entry for a name.

    An entry is a line of a summary table, a ``py:`` directive, or a
    ``:data:`` link (for the two names that a summary table cannot show).
    """
    page = (Path(app.srcdir) / "reference" / "api" / "imports.rst").read_text()
    entry = r"^    ~?[\w.]+\.(\w+)$|^\.\. py:\w+:: (\w+)|:data:`~[\w.]+\.(\w+)`"
    listed = {name for found in re.findall(entry, page, re.M) for name in found}
    missing = sorted(set(mciwb.imports.__all__) - listed)
    if missing:
        raise ExtensionError(f"reference/api/imports.rst does not list {missing}")


def resolve_init_annotations(app: Sphinx) -> None:
    """Turn the string annotations of constructors into the types they name.

    In a module with ``from __future__ import annotations``, Sphinx lists the
    types of a class's constructor arguments as the text in the source
    (``Path``), which does not link. This gives it the types themselves.
    """
    for info in pkgutil.walk_packages(mciwb.__path__, "mciwb."):
        if info.name.startswith("mciwb.demo"):
            continue
        module = importlib.import_module(info.name)
        for cls in vars(module).values():
            init = vars(cls).get("__init__") if inspect.isclass(cls) else None
            if inspect.isfunction(init) and cls.__module__ == module.__name__:
                init.__annotations__ = get_type_hints(init)


def setup(app: Sphinx) -> None:
    app.connect("builder-inited", resolve_init_annotations)
    app.connect("builder-inited", write_cli_reference)
    app.connect("builder-inited", check_imports_page)
