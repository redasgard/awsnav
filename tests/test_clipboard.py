"""System clipboard selection (the real tools are never run)."""

import subprocess

import pytest

import awsnav.clipboard as cb

# conftest stubs copy_to_system for every test; keep the real one for these.
REAL_COPY = cb.copy_to_system


@pytest.fixture
def env(monkeypatch):
    cb.is_wsl.cache_clear()
    for var in ("WSL_DISTRO_NAME", "WAYLAND_DISPLAY", "DISPLAY"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setattr(cb.platform, "system", lambda: "Linux")
    monkeypatch.setattr(cb, "_WSL_CLIP", "/nonexistent/clip.exe")
    monkeypatch.setattr("builtins.open", _no_osrelease(open))
    tools = set()
    monkeypatch.setattr(cb.shutil, "which", lambda name: f"/bin/{name}" if name in tools else None)
    yield monkeypatch, tools
    cb.is_wsl.cache_clear()


def _no_osrelease(real_open):
    def fake(path, *a, **kw):
        if path == "/proc/sys/kernel/osrelease":
            raise OSError("not linux")
        return real_open(path, *a, **kw)

    return fake


def test_wsl_uses_clip_exe_with_utf16(env):
    monkeypatch, tools = env
    monkeypatch.setenv("WSL_DISTRO_NAME", "Ubuntu")
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")  # WSLg sets this too; Windows wins
    tools.update({"clip.exe", "wl-copy"})
    assert cb.copy_command() == (["/bin/clip.exe"], "utf-16-le")


def test_linux_desktop_tools(env):
    monkeypatch, tools = env
    tools.update({"wl-copy", "xclip"})
    assert cb.copy_command() is None  # no display at all
    monkeypatch.setenv("DISPLAY", ":0")
    assert cb.copy_command()[0] == ["xclip", "-selection", "clipboard"]
    monkeypatch.setenv("WAYLAND_DISPLAY", "wayland-0")
    assert cb.copy_command()[0] == ["wl-copy"]


def test_mac_uses_pbcopy(env):
    monkeypatch, tools = env
    monkeypatch.setattr(cb.platform, "system", lambda: "Darwin")
    tools.add("pbcopy")
    assert cb.copy_command() == (["pbcopy"], "utf-8")


def test_copy_pipes_encoded_text_and_reports_failures(env, monkeypatch):
    monkeypatch.setattr(cb, "copy_command", lambda: (["/bin/clip.exe"], "utf-16-le"))
    calls = []
    monkeypatch.setattr(cb.subprocess, "run", lambda argv, **kw: calls.append((argv, kw["input"])))
    assert REAL_COPY("é") is None
    assert calls == [(["/bin/clip.exe"], "é".encode("utf-16-le"))]

    def boom(argv, **kw):
        raise subprocess.CalledProcessError(1, argv)

    monkeypatch.setattr(cb.subprocess, "run", boom)
    assert "clip.exe failed" in REAL_COPY("x")
    monkeypatch.setattr(cb, "copy_command", lambda: None)
    assert "no clipboard tool" in REAL_COPY("x")
