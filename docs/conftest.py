"""
pytest collects the docs folder to run doctests. Leave out conf.py, which
fetches the version switcher when it is imported, and the tutorial scripts,
which build in a Minecraft world when they are run: tests/test_system runs
those against the test server.
"""

collect_ignore = ["conf.py", "tutorials/scripts"]
