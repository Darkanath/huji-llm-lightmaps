"""The test suite runs at the default settings.

``toolbox.config`` reads the shared configuration file named by ``$LIGHTMAPS_CONFIG`` when it is
first imported. This package is imported before any test module or conftest, so clearing the
variable here keeps a developer's own file from changing what the suite checks. Tests of other
settings start a new process with the variable set (``tests/unit/test_config_file.py``).
"""

import os

os.environ.pop("LIGHTMAPS_CONFIG", None)
