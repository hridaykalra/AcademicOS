"""Profile paths and Linux single-instance activation."""

from contextlib import contextmanager
import fcntl
from hashlib import sha256
import os
from pathlib import Path

from PySide6.QtNetwork import QLocalServer, QLocalSocket


def profile_directory() -> Path:
    configured = Path(os.environ.get("XDG_DATA_HOME", ""))
    base = configured if configured.is_absolute() else Path.home() / ".local/share"
    return base / "academicos"


@contextmanager
def profile_lock(profile: Path):
    profile.mkdir(parents=True, exist_ok=True, mode=0o700)
    profile.chmod(0o700)
    with (profile / "instance.lock").open("a", encoding="utf-8") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            yield False
        else:
            yield True


def activation_name(profile: Path) -> str:
    key = sha256(os.fsencode(profile.resolve())).hexdigest()[:32]
    return f"academicos-{os.getuid()}-{key}"


def activate_existing(name: str) -> bool:
    import time

    deadline = time.monotonic() + 2
    while time.monotonic() < deadline:
        socket = QLocalSocket()
        socket.connectToServer(name)
        if socket.waitForConnected(100):
            socket.disconnectFromServer()
            return True
        time.sleep(0.05)
    return False


def activation_server(name: str, activate) -> QLocalServer:
    server = QLocalServer()
    server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
    QLocalServer.removeServer(name)
    if not server.listen(name):
        raise RuntimeError("Could not listen for other AcademicOS launches.")

    def on_connection():
        while server.hasPendingConnections():
            socket = server.nextPendingConnection()
            activate()
            socket.deleteLater()

    server.newConnection.connect(on_connection)
    return server
