"""Annuncio mDNS/Bonjour del server OSC, perché app come QLab Remote vedano il workspace in rete (manuale 8.2/8.4).

Usa la libreria `zeroconf` se è installata; altrimenti l'annuncio non parte e `status` lo dice."""
from __future__ import annotations

import socket

SERVICE_TYPES = ("_qlab._tcp.local.", "_osc._udp.local.")
COLLAB_SERVICE_TYPES = ("_showsuite-collab._tcp.local.",)


def local_addresses() -> list:
    addresses = []
    try:
        for entry in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            address = entry[4][0]
            if address.startswith("127.") == False and address not in addresses:
                addresses.append(address)
    except OSError:
        pass
    if len(addresses) == 0:
        addresses.append("127.0.0.1")
    return addresses


class ServiceAnnouncer:
    """Registra il workspace come servizio di rete. `engine_factory` permette di sostituire zeroconf nei test."""

    def __init__(self, engine_factory=None, service_types: tuple = SERVICE_TYPES, app_name: str = "ShowSuite Cue"):
        self.engine_factory = engine_factory
        self.service_types = service_types
        self.app_name = app_name
        self.engine = None
        self.registered: list = []
        self.status = "non avviato"

    def start(self, workspace_name: str, port: int) -> bool:
        self.stop()
        try:
            if self.engine_factory is not None:
                self.engine = self.engine_factory()
                info_class = None
            else:
                from zeroconf import ServiceInfo, Zeroconf
                self.engine = Zeroconf()
                info_class = ServiceInfo
        except ImportError:
            self.status = "libreria zeroconf non installata"
            return False
        except OSError as error:
            self.status = "mDNS non disponibile: " + str(error)
            return False
        addresses = [socket.inet_aton(address) for address in local_addresses()]
        for service_type in self.service_types:
            name = "%s.%s" % (workspace_name, service_type)
            if info_class is not None:
                info = info_class(service_type, name, addresses=addresses, port=port, properties={"app": self.app_name})
            else:
                info = {"type": service_type, "name": name, "port": port, "addresses": addresses}
            try:
                self.engine.register_service(info)
            except Exception as error:
                self.status = "registrazione mDNS fallita: " + str(error)
                self.stop()
                return False
            self.registered.append(info)
        self.status = "annunciato come %s" % workspace_name
        return True

    def stop(self) -> None:
        if self.engine is None:
            return
        for info in self.registered:
            try:
                self.engine.unregister_service(info)
            except Exception:
                pass
        self.registered = []
        try:
            self.engine.close()
        except Exception:
            pass
        self.engine = None
        self.status = "non avviato"


def browse_primaries(timeout: float = 2.0, backend=None) -> list:
    """Cerca in rete i primary di collaborazione: lista di {"name", "host", "port"}. `backend(timeout)` sostituisce zeroconf nei test."""
    if backend is not None:
        return backend(timeout)
    try:
        import time
        from zeroconf import ServiceBrowser, ServiceListener, Zeroconf
    except ImportError:
        return []
    found: dict = {}

    class Listener(ServiceListener):
        def add_service(self, zc, service_type, name):
            info = zc.get_service_info(service_type, name, timeout=1000)
            if info is not None and len(info.addresses) > 0:
                found[name] = {"name": name.split(".")[0], "host": socket.inet_ntoa(info.addresses[0]), "port": info.port}

        def update_service(self, zc, service_type, name):
            self.add_service(zc, service_type, name)

        def remove_service(self, zc, service_type, name):
            found.pop(name, None)

    try:
        engine = Zeroconf()
    except OSError:
        return []
    try:
        browsers = [ServiceBrowser(engine, service_type, Listener()) for service_type in COLLAB_SERVICE_TYPES]
        time.sleep(timeout)
        for browser in browsers:
            browser.cancel()
    finally:
        engine.close()
    return list(found.values())
