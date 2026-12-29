"""Keep tests that start the real app away from the user's own files."""
import os
import tempfile
from unittest.mock import patch


def use_temp_data_dir(test_case) -> str:
    """Point the user data folder at a temporary one until the end of the test."""
    folder = tempfile.TemporaryDirectory()
    test_case.addCleanup(folder.cleanup)
    env = patch.dict(os.environ, {"THERMALIZED_DATA_DIR": folder.name})
    env.start()
    test_case.addCleanup(env.stop)
    return folder.name
