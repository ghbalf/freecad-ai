"""Tests for MainThreadToolExecutor."""
import threading
import time
from unittest.mock import MagicMock

import pytest

from freecad_ai.tools.executor_utils import MainThreadToolExecutor
from freecad_ai.tools.registry import ToolDefinition, ToolRegistry, ToolResult


class TestMainThreadToolExecutor:
    def test_init(self):
        executor = MainThreadToolExecutor()
        assert executor._registry is None

    def test_set_registry(self):
        executor = MainThreadToolExecutor()
        mock_registry = MagicMock()
        executor.set_registry(mock_registry)
        assert executor._registry is mock_registry

    def test_do_execute_success(self):
        executor = MainThreadToolExecutor()
        mock_registry = MagicMock()
        expected = ToolResult(success=True, output="ok")
        mock_registry.execute.return_value = expected
        executor.set_registry(mock_registry)

        holder = {"result": None}
        executor._do_execute_sync("test_tool", {"arg": "val"}, holder)
        assert holder["result"] is expected
        mock_registry.execute.assert_called_once_with("test_tool", {"arg": "val"})

    def test_do_execute_exception_returns_error_result(self):
        executor = MainThreadToolExecutor()
        mock_registry = MagicMock()
        mock_registry.execute.side_effect = RuntimeError("FreeCAD crashed")
        executor.set_registry(mock_registry)

        holder = {"result": None}
        executor._do_execute_sync("bad_tool", {}, holder)
        assert holder["result"].success is False
        assert "FreeCAD crashed" in holder["result"].error

    def test_execute_direct_when_no_qt(self):
        """Without Qt dispatch, execute() runs directly on calling thread."""
        executor = MainThreadToolExecutor()
        mock_registry = MagicMock()
        expected = ToolResult(success=True, output="ok")
        mock_registry.execute.return_value = expected
        executor.set_registry(mock_registry)

        result = executor.execute("tool", {"x": 1})
        assert result is expected


# ── main_thread=False tools (#114) ─────────────────────────

@pytest.fixture(scope="module")
def qapp():
    QtWidgets = pytest.importorskip("PySide6.QtWidgets")
    return QtWidgets.QApplication.instance() or QtWidgets.QApplication([])


def _call_from_worker(qapp, fn):
    """Run fn on a plain thread while this (GUI) thread spins the event loop."""
    box = {}
    worker = threading.Thread(target=lambda: box.update(value=fn()))
    worker.start()
    deadline = time.monotonic() + 5
    while worker.is_alive() and time.monotonic() < deadline:
        qapp.processEvents()
        time.sleep(0.01)
    worker.join(1)
    assert not worker.is_alive(), "worker never finished"
    return box["value"], worker.ident


def _thread_recording_registry():
    seen = {}
    reg = ToolRegistry()
    for name, main in (("gui_tool", True), ("worker_tool", False)):
        reg.register(ToolDefinition(
            name=name, description=name, parameters=[], main_thread=main,
            handler=lambda _n=name: (seen.__setitem__(_n, threading.get_ident())
                                     or ToolResult(success=True, output=_n))))
    return reg, seen


def test_main_thread_defaults_to_true():
    tool = ToolDefinition(name="t", description="", parameters=[],
                          handler=lambda: None)
    assert tool.main_thread is True


def test_runs_on_caller_only_for_main_thread_false():
    executor = MainThreadToolExecutor()
    reg, _ = _thread_recording_registry()
    executor.set_registry(reg)
    assert executor._runs_on_caller("worker_tool") is True
    assert executor._runs_on_caller("gui_tool") is False
    assert executor._runs_on_caller("unknown") is False


def test_runs_on_caller_is_false_for_mock_registries():
    executor = MainThreadToolExecutor()
    executor.set_registry(MagicMock())
    assert executor._runs_on_caller("anything") is False


class TestQtDispatch:
    def test_ordinary_tool_runs_on_the_gui_thread(self, qapp):
        from freecad_ai.tools.executor_utils import QtMainThreadToolExecutor
        reg, seen = _thread_recording_registry()
        executor = QtMainThreadToolExecutor()
        executor.set_registry(reg)
        result, _ = _call_from_worker(qapp, lambda: executor.execute("gui_tool", {}))
        assert result.success and seen["gui_tool"] == threading.get_ident()

    def test_main_thread_false_tool_runs_on_the_calling_thread(self, qapp):
        from freecad_ai.tools.executor_utils import QtMainThreadToolExecutor
        reg, seen = _thread_recording_registry()
        executor = QtMainThreadToolExecutor()
        executor.set_registry(reg)
        result, worker_ident = _call_from_worker(
            qapp, lambda: executor.execute("worker_tool", {}))
        assert result.success and seen["worker_tool"] == worker_ident


# ── run_on_main / current_thread_interrupted (#114) ────────

class TestRunOnMain:
    def test_runs_on_the_gui_thread_and_returns_the_value(self, qapp):
        from freecad_ai.tools import executor_utils
        value, _ = _call_from_worker(
            qapp, lambda: executor_utils.run_on_main(threading.get_ident))
        assert value == threading.get_ident()

    def test_reraises_in_the_caller(self, qapp):
        from freecad_ai.tools import executor_utils

        def boom():
            raise RuntimeError("no doc")

        def call():
            try:
                executor_utils.run_on_main(boom)
            except RuntimeError as e:
                return str(e)

        value, _ = _call_from_worker(qapp, call)
        assert value == "no doc"

    def test_on_the_gui_thread_it_calls_directly(self, qapp):
        from freecad_ai.tools import executor_utils
        assert executor_utils.run_on_main(threading.get_ident) == threading.get_ident()

    def test_without_qt_it_calls_directly(self, monkeypatch):
        from freecad_ai.tools import executor_utils
        monkeypatch.setattr(executor_utils, "_HAS_QT", False)
        assert executor_utils.run_on_main(lambda: 42) == 42

    def test_interruption_of_a_qthread_is_seen(self, qapp):
        from freecad_ai.tools import executor_utils
        from freecad_ai.ui.compat import QtCore

        class T(QtCore.QThread):
            def run(self):
                self.before = executor_utils.current_thread_interrupted()
                self.requestInterruption()
                self.after = executor_utils.current_thread_interrupted()

        t = T()
        t.start()
        assert t.wait(5000)
        assert (t.before, t.after) == (False, True)

    def test_plain_thread_is_never_interrupted(self, qapp):
        from freecad_ai.tools import executor_utils
        box = {}
        t = threading.Thread(
            target=lambda: box.update(v=executor_utils.current_thread_interrupted()))
        t.start()
        t.join(5)
        assert box["v"] is False


# ── overlapping calls and a busy main thread (#182) ────────

def _timed_registry(ran):
    """'slow' blocks the GUI thread for 0.6 s; 'quick' returns at once."""
    reg = ToolRegistry()

    def slow():
        ran.append("slow")
        time.sleep(0.6)
        return ToolResult(success=True, output="slow done")

    def quick():
        ran.append("quick")
        return ToolResult(success=True, output="quick done")

    for name, fn in (("slow", slow), ("quick", quick)):
        reg.register(ToolDefinition(name=name, description=name, parameters=[], handler=fn))
    return reg


def _run_workers(qapp, calls, *, spin=True, seconds=5):
    """Start each (delay, fn) on its own thread; spin the GUI loop until all end."""
    results = [None] * len(calls)
    threads = []
    for i, (delay, fn) in enumerate(calls):
        def run(i=i, delay=delay, fn=fn):
            time.sleep(delay)
            results[i] = (fn(), time.monotonic())
        threads.append(threading.Thread(target=run))
    start = time.monotonic()
    for t in threads:
        t.start()
    deadline = start + seconds
    while any(t.is_alive() for t in threads) and time.monotonic() < deadline:
        if spin:
            qapp.processEvents()
        time.sleep(0.01)
    for t in threads:
        t.join(1)
    assert not any(t.is_alive() for t in threads), "a worker never finished"
    return [(r, t - start) for r, t in results]


class TestOverlappingCalls:
    def test_each_caller_gets_its_own_result(self, qapp):
        """Regression: a shared wait condition + wakeAll() woke the second
        caller when the first call finished, and it returned None."""
        from freecad_ai.tools.executor_utils import QtMainThreadToolExecutor
        ran = []
        executor = QtMainThreadToolExecutor()
        executor.set_registry(_timed_registry(ran))
        (a, _), (b, _) = _run_workers(qapp, [
            (0, lambda: executor.execute("slow", {})),
            (0.1, lambda: executor.execute("quick", {})),
        ])
        assert a is not None and a.output == "slow done"
        assert b is not None and b.output == "quick done"
        assert ran == ["slow", "quick"]

    def test_without_a_limit_a_queued_call_waits(self, qapp):
        from freecad_ai.tools.executor_utils import QtMainThreadToolExecutor
        ran = []
        executor = QtMainThreadToolExecutor()
        executor.set_registry(_timed_registry(ran))
        _, (b, _) = _run_workers(qapp, [
            (0, lambda: executor.execute("slow", {})),
            (0.1, lambda: executor.execute("quick", {})),
        ])
        assert b.success

    def test_busy_answer_names_the_running_call_and_drops_the_queued_one(self, qapp):
        from freecad_ai.tools.executor_utils import QtMainThreadToolExecutor
        ran = []
        executor = QtMainThreadToolExecutor(queue_timeout=0.2)
        executor.set_registry(_timed_registry(ran))
        (a, _), (b, b_at) = _run_workers(qapp, [
            (0, lambda: executor.execute("slow", {})),
            (0.1, lambda: executor.execute("quick", {})),
        ])
        # let any stray queued event run
        for _ in range(20):
            qapp.processEvents()
            time.sleep(0.01)
        assert a.success
        assert b.success is False
        assert "'slow'" in b.error and "'quick'" in b.error and "not run" in b.error
        assert b_at < 0.55, "the busy answer must not wait for the running call"
        assert ran == ["slow"], "a call the server gave up on must never run"

    def test_busy_without_a_running_tool(self, qapp):
        """The GUI thread is blocked by something else (a dialog, a recompute)."""
        from freecad_ai.tools.executor_utils import QtMainThreadToolExecutor
        ran = []
        executor = QtMainThreadToolExecutor(queue_timeout=0.2)
        executor.set_registry(_timed_registry(ran))
        [(b, _)] = _run_workers(qapp, [(0, lambda: executor.execute("quick", {}))],
                                spin=False)
        for _ in range(20):
            qapp.processEvents()
            time.sleep(0.01)
        assert b.success is False
        assert "main thread" in b.error and "'quick'" in b.error
        assert ran == []


def test_mcp_server_executor_has_a_queue_limit():
    pytest.importorskip("PySide6.QtWidgets")
    from freecad_ai.mcp import gui_server
    _, executor = gui_server._default_backend()
    assert executor.queue_timeout == gui_server.TOOL_QUEUE_TIMEOUT
    assert 0 < gui_server.TOOL_QUEUE_TIMEOUT <= 60
