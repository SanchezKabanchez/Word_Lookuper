"""Temporary: is every thread of the game suspended between the answers?"""
import ctypes
import os
import pathlib
import subprocess
import sys
import tempfile
import time

import psutil

sys.path[:0] = [os.getcwd(), os.path.join(os.getcwd(), "tests")]
import test_pause_pulse as tests  # noqa: E402
import word_lookup_pause as pause  # noqa: E402

k = ctypes.WinDLL("kernel32")
k.OpenThread.restype = ctypes.c_void_p
for name in ("SuspendThread", "ResumeThread", "CloseHandle"):
    getattr(k, name).argtypes = [ctypes.c_void_p]


def counts(process):
    """The suspend count of every thread: SuspendThread returns the previous one."""
    result = {}
    for thread in process.threads():
        handle = k.OpenThread(2, False, thread.id)
        result[thread.id] = k.SuspendThread(handle)
        k.ResumeThread(handle)
        k.CloseHandle(handle)
    return result


folder = pathlib.Path(tempfile.mkdtemp())
(folder / "game.py").write_text(tests.GAME, encoding="utf-8")
for kind in ("simple", "helped"):
    for pulses in (False, True):
        game = subprocess.Popen([sys.executable, str(folder / "game.py"), kind], stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True)

        def state(game=game):
            game.stdin.write("state\n")
            game.stdin.flush()
            return [int(value) for value in game.stdout.readline().split()]

        window = int(game.stdout.readline())
        pid = ctypes.c_ulong()
        main = ctypes.windll.user32.GetWindowThreadProcessId(ctypes.c_void_p(window), ctypes.byref(pid))
        target = psutil.Process(pid.value)
        time.sleep(0.5)
        before = state()
        guard = pause.GamePauseGuard(target.pid, target.create_time(), 20, recovery_dir=str(folder))
        guard.window = window if pulses else 0
        guard.start()
        seen, hung = [], 0
        for step in range(75):
            time.sleep(0.1)
            hung += bool(ctypes.windll.user32.IsHungAppWindow(ctypes.c_void_p(window)))
            if step % 10 == 5:
                cpu = sum(target.cpu_times()[:2])
                seen.append((round(0.1 * step, 1), target.status(), counts(target), round(cpu, 2)))
        guard.release()
        after = state()
        time.sleep(0.5)
        print(f"## {kind}, pulses={pulses}: frames={after[0] - before[0]}, sizes={after[1] - before[1]}, hung={hung}, "
              f"no answer={guard.unanswered}, main thread={main}, runs after={state()[0] - after[0]}")
        for item in seen:
            print("   note", item, flush=True)
        game.kill()
