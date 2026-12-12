import os
import shutil
import subprocess
from pathlib import Path

from leoworld_control_center import APP_ID, __version__
from leoworld_control_center.app import configure_application, resolve_app_icon


def test_app_version_and_desktop_metadata(qapp):
    assert __version__ == "0.3.0"
    assert APP_ID == "org.leoworld.ControlCenter"

    icon = configure_application(qapp)
    assert qapp.desktopFileName() == APP_ID
    assert qapp.applicationName() == "LeoWorld Control Center"
    assert qapp.applicationVersion() == "0.3.0"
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
