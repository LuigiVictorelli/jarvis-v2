"""Write local Windows shortcuts without starting Jarvis."""

import subprocess
import sys
from pathlib import Path

import pythoncom
from win32comext.shell import shell


def prepare():
    root = Path(__file__).resolve().parent
    pythonw = Path(sys.executable).with_name("pythonw.exe")
    if not pythonw.is_file():
        raise FileNotFoundError(pythonw)
    subprocess.run([root / "jarvis" / "frost" / "build.cmd"], check=True)
    for name, args in (
        ("Jarvis", "-m jarvis"),
        ("Jarvis - Grok Bot only", "-m jarvis --grok-only"),
    ):
        link = pythoncom.CoCreateInstance(
            shell.CLSID_ShellLink,
            None,
            pythoncom.CLSCTX_INPROC_SERVER,
            shell.IID_IShellLink,
        )
        save(link, root, pythonw, name, args)


def save(link, root, pythonw, name, args):
    link.SetPath(str(pythonw))
    link.SetArguments(args)
    link.SetWorkingDirectory(str(root))
    link.SetIconLocation(str(root / "jarvis" / "jarvis.ico"), 0)
    link.QueryInterface(pythoncom.IID_IPersistFile).Save(str(root / f"{name}.lnk"), 0)


if __name__ == "__main__":
    prepare()
