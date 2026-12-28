"""Writes down which of Django's deprecation warnings a test run gave, and whose line it was.

Python imports a module of this name before anything else, so warnings during the imports count too. A probe puts this folder on
PYTHONPATH if it's asked for --details. What is raised, shown or refused stays as it is.
"""

import atexit
import json
import os
import sys
import warnings

FOLDER = os.environ.get("ROOMKIT_WARNINGS_FOLDER")
PROJECT = os.environ.get("ROOMKIT_WARNINGS_PROJECT", "")
PACKAGES = f"{os.sep}site-packages{os.sep}"
found = {}


def place(filename):
    """The package and the file in it, or nothing for Python's own modules and for manage.py, through which everything goes."""
    if PACKAGES in filename:
        name = filename.rpartition(PACKAGES)[2]
        return name.partition(os.sep)[0].removesuffix(".py"), name
    if PROJECT and filename.startswith(PROJECT + os.sep) and os.path.basename(filename) != "manage.py":
        return "the project", filename[len(PROJECT) + 1:]
    return None


def origin(filename, line):
    """The nearest line outside of Django. What Django itself says about the place can be one of its own lines."""
    frame = sys._getframe(2)
    while frame:
        where = place(frame.f_code.co_filename)
        if where and where[0] != "django":
            return (*where, frame.f_lineno)
        frame = frame.f_back
    # Such as a setting that Django reads by itself.
    return (*(place(filename) or ("the project", os.path.basename(filename))), line)


def noting(show):
    def note(message, category, filename, lineno, file=None, line=None):
        if category.__module__.partition(".")[0] == "django" and issubclass(category, (DeprecationWarning, PendingDeprecationWarning)):
            key = (category.__name__, *origin(filename, lineno), str(message)[:300])
            found[key] = found.get(key, 0) + 1
        show(message, category, filename, lineno, file, line)

    return note


def write():
    items = [dict(zip(("class", "package", "file", "line", "message"), key, strict=True), count=count) for key, count in found.items()]
    with open(os.path.join(FOLDER, f"{os.getpid()}.json"), "w", encoding="utf-8") as file:
        json.dump(items, file)


if FOLDER:
    warnings.showwarning = noting(warnings.showwarning)
    atexit.register(write)
