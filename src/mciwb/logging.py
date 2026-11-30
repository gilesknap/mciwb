"""
Logging for mciwb: one logger named ``mciwb`` that writes to stderr.
"""

import logging
import sys

log = logging.getLogger("mciwb")


class _StderrHandler(logging.StreamHandler):
    """
    A StreamHandler that writes to whatever sys.stderr is at the time of
    logging, so that redirection (e.g. by pytest or typer's CliRunner)
    captures mciwb's log output
    """

    @property
    def stream(self):  # type: ignore[override]
        return sys.stderr

    @stream.setter
    def stream(self, _value):
        pass


handler = _StderrHandler()


def exception_handler(exception_type, exception, traceback):
    """
    An IPython traceback hook that reports exceptions in one line, unless
    debug logging is enabled
    """
    if log.level > logging.DEBUG:
        log.error("%s: %s", exception_type.__name__, exception)
    log.debug("", exc_info=True)


def init_logging(debug: bool):
    """
    Set up the mciwb log, which writes to stderr.

    ``mciwb run`` and ``mciwb shell`` call this for you (with *debug* set by
    their ``--debug`` option). A script that is run with plain ``python``
    calls it itself: until it does, only mciwb's warnings and errors are
    shown, in Python's default format. It can be called again to change the
    level, as :meth:`~mciwb.Iwb.debug` does.

    Args:
        debug: False for messages of level INFO and above, as
            ``INFO:<tab>message``. True for DEBUG messages too, each with
            the file, line number and function that logged it.

    Example::

        from mciwb.imports import Iwb
        from mciwb.logging import init_logging

        init_logging(debug=False)
        world = Iwb()  # logs "INFO:   Connected to localhost on 20100"
    """
    if debug:
        log.setLevel(logging.DEBUG)
        formatter = logging.Formatter(
            "%(levelname)s: %(pathname)s:%(lineno)d %(funcName)s \n\t%(message)s"
        )
    else:
        log.setLevel(logging.INFO)
        formatter = logging.Formatter("%(levelname)s:\t%(message)s")

    handler.setFormatter(formatter)
    if handler not in log.handlers:
        log.addHandler(handler)

    log.debug("Debugging logging initialized")
