import sys
import sysconfig


def test_runtime() -> None:
    assert sys.version_info[:2] == (3, 12)
    assert sysconfig.get_platform() == "win-amd64"
