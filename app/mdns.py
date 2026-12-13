"""Anúncio mDNS de `miko.local` para o celular achar o PC mesmo com IP dinâmico."""

from __future__ import annotations

import logging
import os
import socket
import threading
from collections.abc import Callable

log = logging.getLogger("miko.mdns")


class MdnsAdvertiser:
    def __init__(
        self,
        hostname: str,
        port: int,
        ip_provider: Callable[[], str],
        interval: float = 30.0,
    ) -> None:
        self.hostname = (hostname or "miko.local").strip().rstrip(".") or "miko.local"
        self.port = int(port)
        self.ip_provider = ip_provider
        self.interval = max(10.0, float(interval))
        self._zeroconf = None
        self._info = None
        self._thread: threading.Thread | None = None
        self._stop = threading.Event()
        self.active = False
        self.error: str | None = None
        self.ip = ""

    def _service_info(self, ip: str):
        from zeroconf import ServiceInfo

        instance = f"Miko-{socket.gethostname()}-{os.getpid()}".replace(" ", "-")
        return ServiceInfo(
            "_miko._tcp.local.",
            f"{instance}._miko._tcp.local.",
            addresses=[socket.inet_aton(ip)],
            port=self.port,
            properties={"path": "/", "name": "Miko"},
            server=f"{self.hostname}.",
        )

    def start(self) -> bool:
        try:
            from zeroconf import Zeroconf

            ip = self.ip_provider()
            if not ip:
                raise RuntimeError("IP da LAN não detectado")
            self._zeroconf = Zeroconf(interfaces=[ip])
            self._info = self._service_info(ip)
            self._zeroconf.register_service(
                self._info,
                allow_name_change=True,
                cooperating_responders=True,
            )
            self.active = True
            self.error = None
            self.ip = ip
            self._stop.clear()
            self._thread = threading.Thread(
                target=self._loop, name="miko-mdns", daemon=True
            )
            self._thread.start()
            log.info("mDNS ativo: %s -> %s", self.hostname, ip)
            return True
        except Exception as exc:  # noqa: BLE001 - mDNS é um extra
            self.active = False
            self.error = str(exc) or type(exc).__name__
            log.warning("mDNS indisponível: %s: %s", type(exc).__name__, exc)
            return False

    def _loop(self) -> None:
        while not self._stop.wait(self.interval):
            ip = self.ip_provider()
            if not ip or ip == self.ip or self._zeroconf is None:
                continue
            try:
                if self._info is not None:
                    self._zeroconf.unregister_service(self._info)
                self._info = self._service_info(ip)
                self._zeroconf.register_service(self._info)
                self.ip = ip
                self.error = None
                log.info("mDNS atualizado para %s", ip)
            except Exception as exc:
                self.error = str(exc)
                log.debug("falha ao atualizar mDNS", exc_info=True)

    def stop(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=2)
            self._thread = None
        if self._zeroconf is not None:
            try:
                if self._info is not None:
                    self._zeroconf.unregister_service(self._info)
                self._zeroconf.close()
            except Exception:
                log.debug("erro ao fechar mDNS", exc_info=True)
            self._zeroconf = None
            self._info = None
        self.active = False

    def status(self) -> dict[str, object]:
        return {
            "active": self.active,
            "hostname": self.hostname,
            "ip": self.ip,
            "error": self.error,
        }
