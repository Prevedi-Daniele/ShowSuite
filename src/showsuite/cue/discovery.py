"""Annuncio mDNS/Bonjour del server OSC, perché app come QLab Remote vedano il workspace in rete (manuale 8.2/8.4).

Usa la libreria `zeroconf` se è installata; altrimenti l'annuncio non parte e `status` lo dice."""
from __future__ import annotations

import socket

SERVICE_TYPES = ("_qlab._tcp.local.", "_osc._udp.local.")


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

    def __init__(self, engine_factory=None):
        self.engine_factory = engine_factory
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
        for service_type in SERVICE_TYPES:
            name = "%s.%s" % (workspace_name, service_type)
            if info_class is not None:
                info = info_class(service_type, name, addresses=addresses, port=port, properties={"app": "ShowSuite Cue"})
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
