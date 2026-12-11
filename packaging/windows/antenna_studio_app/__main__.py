"""The installed app runs this module: it opens the desktop app.

``antenna_studio`` itself is not used as the app module, because ``python -m antenna_studio`` runs the
command-line interface.

Runs happen in a child process (``multiprocessing``, spawn). In the installed app the program is
``Antenna Studio.exe``, not a Python interpreter, so the child cannot be started with ``python -c``:

- marking the app as bundled (``sys.frozen``) makes multiprocessing start children as
  ``Antenna Studio.exe --multiprocessing-fork ...``, and ``freeze_support()`` turns such a start
  into the child's work instead of a second window;
- the app's launcher leaves ``sys.executable`` empty, so it (and ``sys._base_executable``, which
  multiprocessing also reads) is set to the app's own program.
"""

import multiprocessing
import os
import sys

if not sys.executable:
    sys.executable = os.path.abspath(sys.argv[0])
sys._base_executable = sys.executable  # type: ignore[attr-defined]
sys.frozen = True  # type: ignore[attr-defined]
multiprocessing.set_executable(sys.executable)
multiprocessing.freeze_support()

from antenna_studio.gui.app import main  # noqa: E402  (after freeze_support, so children never load the GUI)

main()
