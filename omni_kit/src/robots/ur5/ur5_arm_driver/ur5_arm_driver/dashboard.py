"""Thin facade over ur_rtde's DashboardClient (port 29999).

ur_rtde already exposes the full Dashboard surface; this wrapper adds
lazy connect, idempotent disconnect, and a "close popups before unlock"
helper tuned to the protective-stop recovery flow in PROJECT_BRIEF §12.2.
"""

import logging
from typing import Optional

from dashboard_client import DashboardClient as _DashboardClient


_log = logging.getLogger(__name__)


class UR5Dashboard:
    def __init__(self, host: str):
        self._host = host
        self._client: Optional[_DashboardClient] = None

    def connect(self) -> bool:
        if self._client is not None:
            try:
                if self._client.isConnected():
                    return True
            except Exception:
                pass
        try:
            self._client = _DashboardClient(self._host)
            self._client.connect()
            return self._client.isConnected()
        except Exception as exc:
            _log.warning("dashboard connect failed: %s", exc)
            self._client = None
            return False

    def disconnect(self) -> None:
        if self._client is None:
            return
        try:
            if self._client.isConnected():
                self._client.disconnect()
        except Exception:
            pass
        finally:
            self._client = None

    def unlock_protective_stop(self) -> bool:
        if not self.connect():
            return False
        # Popups must be cleared before unlockProtectiveStop is accepted.
        for closer in ("closeSafetyPopup", "closePopup"):
            try:
                getattr(self._client, closer)()
            except Exception:
                pass
        try:
            self._client.unlockProtectiveStop()
            return True
        except Exception as exc:
            _log.error("unlockProtectiveStop failed: %s", exc)
            return False

    def stop_program(self) -> bool:
        if not self.connect():
            return False
        try:
            self._client.stop()
            return True
        except Exception as exc:
            _log.error("dashboard stop failed: %s", exc)
            return False

    def safety_mode(self) -> str:
        if not self.connect():
            return ""
        try:
            return str(self._client.safetymode())
        except Exception:
            return ""
