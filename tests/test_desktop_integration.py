from pathlib import Path
import os
import shutil
import subprocess

from leoworld_control_center import APP_ID, __version__
from leoworld_control_center.app import configure_application, resolve_app_icon


def test_app_version_and_desktop_metadata(qapp):
    assert __version__ == "0.2.0"
    assert APP_ID == "org.leoworld.ControlCenter"

    icon = configure_application(qapp)
    assert qapp.desktopFileName() == APP_ID
    assert qapp.applicationName() == "LeoWorld Control Center"
    assert qapp.applicationVersion() == "0.2.0"
    assert not icon.isNull()
    assert not resolve_app_icon().isNull()


def test_packaging_files_exist_and_desktop_entry_validates():
    root = Path(__file__).resolve().parents[1]
    desktop = root / "packaging" / f"{APP_ID}.desktop"
    metainfo = root / "packaging" / f"{APP_ID}.metainfo.xml"
    icon = root / "src" / "leoworld_control_center" / "assets" / f"{APP_ID}.svg"

    assert desktop.is_file()
    assert metainfo.is_file()
    assert icon.is_file()

    content = desktop.read_text(encoding="utf-8")
    assert "Name=LeoWorld Control Center" in content
    assert f"Icon={APP_ID}" in content
    assert f"StartupWMClass={APP_ID}" in content

    validator = shutil.which("desktop-file-validate")
    if validator:
        res = subprocess.run(
            [validator, str(desktop)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert res.returncode == 0, res.stderr


def test_install_and_uninstall_desktop_scripts_preserve_unrelated_files(tmp_path):
    root = Path(__file__).resolve().parents[1]
    install_script = root / "scripts" / "install-desktop.sh"
    uninstall_script = root / "scripts" / "uninstall-desktop.sh"

    apps_dir = tmp_path / "applications"
    apps_dir.mkdir(parents=True)
    unrelated = apps_dir / "unrelated-app.desktop"
    unrelated.write_text("[Desktop Entry]\nName=Other\n", encoding="utf-8")

    env = dict(os.environ, XDG_DATA_HOME=str(tmp_path))
    ins = subprocess.run(
        [str(install_script)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert ins.returncode == 0, ins.stderr

    installed_desktop = apps_dir / f"{APP_ID}.desktop"
    installed_icon = (
        tmp_path / "icons" / "hicolor" / "scalable" / "apps" / f"{APP_ID}.svg"
    )
    installed_meta = tmp_path / "metainfo" / f"{APP_ID}.metainfo.xml"
    assert installed_desktop.is_file()
    assert installed_icon.is_file()
    assert installed_meta.is_file()

    unins = subprocess.run(
        [str(uninstall_script)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert unins.returncode == 0, unins.stderr

    assert not installed_desktop.exists()
    assert not installed_icon.exists()
    assert not installed_meta.exists()
    assert unrelated.is_file()


def test_install_desktop_blocks_dangling_symlinks_and_replaces_safely_with_force(
    tmp_path,
):
    root = Path(__file__).resolve().parents[1]
    install_script = root / "scripts" / "install-desktop.sh"

    data_home = tmp_path / "data"
    apps_dir = data_home / "applications"
    apps_dir.mkdir(parents=True)
    outside_target = tmp_path / "sensitive-target.txt"
    outside_target.write_text("do-not-overwrite\n", encoding="utf-8")

    # Dangling symlink for desktop destination and live symlink for icon destination.
    dangling_desktop = apps_dir / f"{APP_ID}.desktop"
    dangling_desktop.symlink_to(tmp_path / "nonexistent-target.desktop")

    icon_dir = data_home / "icons" / "hicolor" / "scalable" / "apps"
    icon_dir.mkdir(parents=True)
    live_symlink_icon = icon_dir / f"{APP_ID}.svg"
    live_symlink_icon.symlink_to(outside_target)

    unrelated = apps_dir / "unrelated-other.desktop"
    unrelated.write_text("[Desktop Entry]\nName=Keep\n", encoding="utf-8")

    env = dict(os.environ, XDG_DATA_HOME=str(data_home))
    blocked = subprocess.run(
        [str(install_script)],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert blocked.returncode != 0
    assert "Refusing to overwrite" in blocked.stderr
    assert dangling_desktop.is_symlink()
    assert outside_target.read_text(encoding="utf-8") == "do-not-overwrite\n"

    forced = subprocess.run(
        [str(install_script), "--force"],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert forced.returncode == 0, forced.stderr
    assert dangling_desktop.is_file() and not dangling_desktop.is_symlink()
    assert live_symlink_icon.is_file() and not live_symlink_icon.is_symlink()
    assert outside_target.read_text(encoding="utf-8") == "do-not-overwrite\n"
    assert unrelated.is_file()


def test_install_desktop_handles_special_characters_in_executable_path(tmp_path):
    root = Path(__file__).resolve().parents[1]
    repo_copy = tmp_path / "my | & app\\dir"
    (repo_copy / "scripts").mkdir(parents=True)
    (repo_copy / "packaging").mkdir(parents=True)
    (repo_copy / "src" / "leoworld_control_center" / "assets").mkdir(parents=True)
    (repo_copy / ".venv" / "bin").mkdir(parents=True)

    shutil.copy2(
        root / "scripts" / "install-desktop.sh",
        repo_copy / "scripts" / "install-desktop.sh",
    )
    shutil.copy2(
        root / "packaging" / f"{APP_ID}.desktop",
        repo_copy / "packaging" / f"{APP_ID}.desktop",
    )
    shutil.copy2(
        root / "packaging" / f"{APP_ID}.metainfo.xml",
        repo_copy / "packaging" / f"{APP_ID}.metainfo.xml",
    )
    shutil.copy2(
        root / "src" / "leoworld_control_center" / "assets" / f"{APP_ID}.svg",
        repo_copy / "src" / "leoworld_control_center" / "assets" / f"{APP_ID}.svg",
    )

    fake_bin = repo_copy / ".venv" / "bin" / "leoworld-cc"
    fake_bin.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    fake_bin.chmod(0o755)

    data_home = tmp_path / "xdg-data"
    env = dict(os.environ, XDG_DATA_HOME=str(data_home))
    res = subprocess.run(
        [str(repo_copy / "scripts" / "install-desktop.sh")],
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert res.returncode == 0, res.stderr

    installed_desktop = data_home / "applications" / f"{APP_ID}.desktop"
    desktop_text = installed_desktop.read_text(encoding="utf-8")
    exec_lines = [line for line in desktop_text.splitlines() if line.startswith("Exec=")]
    assert len(exec_lines) == 1
    assert "|" in exec_lines[0] and "&" in exec_lines[0]
    assert f"packaging/{APP_ID}.desktop" not in exec_lines[0]

    validator = shutil.which("desktop-file-validate")
    if validator:
        val = subprocess.run(
            [validator, str(installed_desktop)],
            capture_output=True,
            text=True,
            check=False,
        )
        assert val.returncode == 0, val.stderr
