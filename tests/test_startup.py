from unittest.mock import Mock

import pytest
import winerror

from jarvis import __main__ as app
from jarvis import tray


@pytest.fixture
def runtime(monkeypatch):
    kernel = Mock()
    kernel.CreateMutexW.return_value = 99
    kernel.CreateJobObjectW.return_value = 77
    job = Mock(JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE=8192)
    job.QueryInformationJobObject.return_value = {
        "BasicLimitInformation": {"LimitFlags": 0}
    }
    monkeypatch.setattr(app, "kernel", kernel)
    monkeypatch.setattr(app, "ct", Mock(get_last_error=lambda: 0))
    monkeypatch.setattr(app, "win32job", job)
    monkeypatch.setattr(app, "win32api", Mock())
    monkeypatch.setattr(app, "logging", Mock())
    monkeypatch.setattr(app, "os", Mock())
    monkeypatch.setattr(app, "sys", Mock(argv=["jarvis", "--grok-only"]))
    job.run = Mock()
    monkeypatch.setattr(tray, "run", job.run)
    return job


def test_second_instance_exits_before_startup(runtime, monkeypatch):
    monkeypatch.setattr(app.ct, "get_last_error", lambda: winerror.ERROR_ALREADY_EXISTS)
    app.main()
    runtime.AssignProcessToJobObject.assert_not_called()
    runtime.run.assert_not_called()


@pytest.mark.parametrize("failure", [None, RuntimeError()])
def test_job_encloses_tray_and_all_children(runtime, failure):
    runtime.run.side_effect = failure
    app.main()
    runtime.run.assert_called_once_with(True)
    flags = runtime.SetInformationJobObject.call_args.args[2]["BasicLimitInformation"][
        "LimitFlags"
    ]
    assert flags == 8192
    assert [c[0] for c in runtime.method_calls][-3:] == [
        "AssignProcessToJobObject",
        "run",
        "TerminateJobObject",
    ]
    runtime.TerminateJobObject.assert_called_once_with(77, 0)


@pytest.mark.parametrize(
    ("monitor", "handle"), [("primary", 2), ("display1", 1), ("DISPLAY9", 2)]
)
def test_monitor_supplies_both_work_area_and_dpi(monitor, handle, monkeypatch):
    def dpi(selected, kind, x, y):
        x._obj.value = 96 * selected.value

    api = Mock()
    api.EnumDisplayMonitors.return_value = [(1, None, None), (2, None, None)]
    api.GetMonitorInfo.side_effect = lambda h: {
        "Device": rf"\\.\DISPLAY{h}",
        "Flags": int(h == 2),
        "Work": (h, 0, 1920, 1040),
    }
    monkeypatch.setattr(tray, "MONITOR", monitor)
    monkeypatch.setattr(tray, "win32api", api)
    monkeypatch.setattr(tray.ct, "OleDLL", lambda name: Mock(GetDpiForMonitor=dpi))
    assert tray.display() == ((handle, 0, 1920, 1040), 96 * handle)
