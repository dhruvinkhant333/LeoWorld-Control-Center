import uuid

from PySide6.QtCore import QEventLoop, QTimer

from leoworld_control_center.core.single_instance import SingleInstanceGuard


def test_single_instance_enforces_activation_and_releases(qapp):
    name = f"leoworld-cc-test-{uuid.uuid4().hex}"
    primary = SingleInstanceGuard(server_name=name)
    secondary = SingleInstanceGuard(server_name=name)

    activations = []
    primary.activate_requested.connect(lambda: activations.append(True))

    assert primary.try_acquire() is True
    assert primary.is_primary is True

    assert secondary.try_acquire() is False
    assert secondary.is_primary is False

    loop = QEventLoop()
    QTimer.singleShot(150, loop.quit)
    loop.exec()

    assert activations == [True]

    primary.release()
    assert primary.is_primary is False

    # A new instance can acquire after clean release.
    replacement = SingleInstanceGuard(server_name=name)
    assert replacement.try_acquire() is True
    replacement.release()
    primary.deleteLater()
    secondary.deleteLater()
    replacement.deleteLater()
    qapp.processEvents()
