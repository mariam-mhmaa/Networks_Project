"""Locate the Windows x64 compiler environment for native station fixtures."""

import os
from pathlib import Path
import shutil
import subprocess
import unittest


def x64_launcher(override):
    """Return vcvars64 or None when an x64 developer prompt is already active."""
    explicit = os.environ.get(override) or os.environ.get("MCT431_VCVARS64")
    if explicit:
        path = Path(explicit)
        if not path.is_file():
            raise FileNotFoundError(f"The configured MSVC launcher does not exist: {path}")
        return path
    if os.name != "nt":
        raise unittest.SkipTest("The native station fixtures require Windows MSVC")
    if os.environ.get("VSCMD_ARG_TGT_ARCH") == "x64" and shutil.which("cl.exe"):
        return None
    program_files = os.environ.get("ProgramFiles(x86)") or os.environ.get("ProgramFiles")
    if program_files:
        finder = Path(program_files) / "Microsoft Visual Studio" / "Installer" / "vswhere.exe"
        if finder.is_file():
            query = subprocess.run(
                [str(finder), "-latest", "-products", "*", "-requires",
                 "Microsoft.VisualStudio.Component.VC.Tools.x86.x64", "-find",
                 r"VC\Auxiliary\Build\vcvars64.bat"],
                capture_output=True, text=True, check=True, timeout=15,
            )
            for candidate in query.stdout.splitlines():
                if Path(candidate).is_file():
                    return Path(candidate)
    raise unittest.SkipTest(
        f"No Windows x64 MSVC developer environment found. Set {override} or MCT431_VCVARS64."
    )


def compile_fixture(build, args, *, override, timeout=90):
    """Compile from a developer prompt or initialize the discovered environment."""
    launcher = x64_launcher(override)
    if launcher is None:
        result = subprocess.run(args, cwd=build, capture_output=True, text=True, timeout=timeout)
    else:
        (build / "compile.cmd").write_text(
            f'@echo off\ncall "{launcher}"\nif errorlevel 1 exit /b %errorlevel%\n'
            + subprocess.list2cmdline(args) + "\nexit /b %errorlevel%\n",
            encoding="utf-8",
        )
        result = subprocess.run(
            ["cmd.exe", "/d", "/c", "compile.cmd"], cwd=build,
            capture_output=True, text=True, timeout=timeout,
        )
    if result.returncode:
        raise RuntimeError(result.stdout + result.stderr)
