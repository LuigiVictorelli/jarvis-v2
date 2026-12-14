import ctypes as ct
import logging
import os
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

import win32api
import win32job
import winerror

kernel = ct.WinDLL("kernel32", use_last_error=True)
kernel.CreateMutexW.restype = kernel.CreateJobObjectW.restype = ct.c_void_p
logger = logging.getLogger(__name__)


def main():
    mutex = kernel.CreateMutexW(None, False, r"Local\Luigi.Jarvis")
    if not mutex:
        raise ct.WinError(ct.get_last_error())
    if ct.get_last_error() == winerror.ERROR_ALREADY_EXISTS:
        return

    logging.basicConfig(
        handlers=[
            RotatingFileHandler(
                Path(__file__).resolve().parents[1] / "jarvis.log",
                maxBytes=4 * 1024 * 1024,
                backupCount=3,
                encoding="utf-8",
                delay=True,
            )
        ],
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
    )
    job = kernel.CreateJobObjectW(None, None)
    if not job:
        raise ct.WinError(ct.get_last_error())
    try:
        kind = win32job.JobObjectExtendedLimitInformation
        limits = win32job.QueryInformationJobObject(job, kind)
        limits["BasicLimitInformation"]["LimitFlags"] |= (
            win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
        )
        win32job.SetInformationJobObject(job, kind, limits)
        win32job.AssignProcessToJobObject(job, win32api.GetCurrentProcess())
        from .tray import run

        if sys.argv[1:] not in ([], ["--grok-only"]):
            raise ValueError("Expected no arguments or --grok-only")
        run(bool(sys.argv[1:]))
    except Exception:
        logger.exception("Jarvis stopped")
    finally:
        win32job.TerminateJobObject(job, 0)
        os._exit(0)


if __name__ == "__main__":
    main()
