"""Collaborazione (manuale QLab 5, 8.1): piu' macchine sullo stesso workspace.

Architettura: la macchina PRIMARY possiede il workspace e fa girare i cue; i REMOTE hanno una replica, ricevono le
modifiche e inviano le proprie. Protocollo: JSON a righe su TCP. Permessi come nel manuale (view / edit / control).
Le modifiche sono per singolo cue ("ultima modifica vince"); i comandi di controllo passano dall'API OSC del primary
con i permessi del collaboratore. I passcode e l'elenco dei collaboratori NON vengono mai sincronizzati.
Differenze dal manuale / NON fatto: nessuna scoperta Bonjour dedicata (si connette per indirizzo e porta), nessun
browser file remoto, nessun undo per collaboratore (l'undo locale della replica non e' coordinato), creare/eliminare/
spostare cue non ha il blocco dell'undo, nessuna crittografia (usare solo su rete fidata/VPN). NON provato su due
macchine reali: i test usano due istanze nello stesso processo via socket locale."""
from __future__ import annotations

import copy
import json
import socket
import threading
import uuid

from .model import Cue, Workspace

PROTECTED_SETTINGS = ("collaboration", "passcodes")
SIMPLE_FIELDS = ["number", "name", "notes", "color", "color_condition", "flagged", "armed", "auto_load",
                 "continue_mode", "pre_wait", "duration", "post_wait", "target_id", "target_number",
                 "second_trigger_action", "second_trigger_on_release", "cart_row", "cart_column"]
DEFAULT_PERMISSIONS = ["view"]


# ------------------------------------------------------------------ stato "piatto" e differenze
def flatten(workspace: Workspace) -> dict:
    cues: dict = {}
    order: dict = {"": [item.unique_id for item in workspace.lists]}

    def walk(cue: Cue) -> None:
        data = cue.to_dict()
        data.pop("children", None)
        cues[cue.unique_id] = data
        if len(cue.children) > 0:
            order[cue.unique_id] = [child.unique_id for child in cue.children]
        for child in cue.children:
            walk(child)

    for container in workspace.lists:
        walk(container)
    settings = {key: copy.deepcopy(value) for key, value in workspace.settings.items() if key not in PROTECTED_SETTINGS}
    return {"meta": {"name": workspace.name, "active_list_id": workspace.active_list_id, "settings": settings,
                     "patches": copy.deepcopy(workspace.patches)}, "order": order, "cues": cues}


def diff_flat(old: dict, new: dict) -> dict:
    changes: dict = {}
    cues = {identifier: data for identifier, data in new["cues"].items() if old["cues"].get(identifier) != data}
    removed = [identifier for identifier in old["cues"] if identifier not in new["cues"]]
    order = {parent: ids for parent, ids in new["order"].items() if old["order"].get(parent) != ids}
    for parent in old["order"]:
        if parent not in new["order"]:
            order[parent] = []
    meta = {key: value for key, value in new["meta"].items() if old["meta"].get(key) != value}
    if len(cues) > 0:
        changes["cues"] = cues
    if len(removed) > 0:
        changes["removed"] = removed
    if len(order) > 0:
        changes["order"] = order
    if len(meta) > 0:
        changes["meta"] = meta
    return changes


def merge_flat(flat: dict, changes: dict) -> None:
    """Aggiunge `changes` allo stato piatto (stesso risultato dell'applicazione al workspace)."""
    for identifier in changes.get("removed", []):
        flat["cues"].pop(identifier, None)
    flat["cues"].update(copy.deepcopy(changes.get("cues", {})))
    for parent, ids in changes.get("order", {}).items():
        if len(ids) == 0:
            flat["order"].pop(parent, None)
        else:
            flat["order"][parent] = list(ids)
    flat["meta"].update(copy.deepcopy(changes.get("meta", {})))


def _copy_into(existing: Cue, data: dict) -> None:
    fresh = Cue.from_dict(data)
    existing.cue_type = fresh.cue_type
    for key in SIMPLE_FIELDS:
        setattr(existing, key, getattr(fresh, key))
    existing.triggers.clear()
    existing.triggers.update(fresh.triggers)
    existing.fade_and_stop_others.clear()
    existing.fade_and_stop_others.update(fresh.fade_and_stop_others)
    existing.duck_others.clear()
    existing.duck_others.update(fresh.duck_others)
    existing.params.clear()
    existing.params.update(fresh.params)


def apply_changes(workspace: Workspace, changes: dict) -> None:
    """Applica le modifiche IN PLACE (gli oggetti Cue esistenti restano gli stessi: i cue in esecuzione non si rompono)."""
    by_id = {cue.unique_id: cue for cue in workspace.all_cues()}
    for identifier in changes.get("removed", []):
        cue = by_id.pop(identifier, None)
        if cue is not None:
            if cue.parent is not None and cue in cue.parent.children:
                cue.parent.children.remove(cue)
            elif cue in workspace.lists:
                workspace.lists.remove(cue)
    for identifier, data in changes.get("cues", {}).items():
        if identifier in by_id:
            _copy_into(by_id[identifier], data)
        else:
            by_id[identifier] = Cue.from_dict(data)
    for parent_id, ids in changes.get("order", {}).items():
        children = [by_id[item] for item in ids if item in by_id]
        if parent_id == "":
            workspace.lists[:] = children
            for child in children:
                child.parent = None
        elif parent_id in by_id:
            parent = by_id[parent_id]
            parent.children[:] = children
            for child in children:
                child.parent = parent
    meta = changes.get("meta", {})
    if "name" in meta:
        workspace.name = meta["name"]
    if "active_list_id" in meta:
        workspace.active_list_id = meta["active_list_id"]
    if "settings" in meta:
        for key, value in meta["settings"].items():
            workspace.settings[key] = copy.deepcopy(value)
    if "patches" in meta:
        workspace.patches.clear()
        workspace.patches.update(copy.deepcopy(meta["patches"]))
    workspace.modified = True


# ------------------------------------------------------------------ trasporto
def send_line(connection: socket.socket, message: dict, lock: threading.Lock) -> bool:
    try:
        with lock:
            connection.sendall((json.dumps(message) + "\n").encode("utf-8"))
        return True
    except OSError:
        return False


def read_lines(connection: socket.socket):
    buffer = b""
    while True:
        try:
            chunk = connection.recv(65536)
        except OSError:
            return
        if chunk == b"":
            return
        buffer = buffer + chunk
        while b"\n" in buffer:
            line, buffer = buffer.split(b"\n", 1)
            if line.strip() != b"":
                yield json.loads(line.decode("utf-8"))


class Collaborator:
    def __init__(self, connection: socket.socket, name: str, machine_id: str, permissions: set):
        self.connection = connection
        self.name = name
        self.machine_id = machine_id
        self.permissions = permissions
        self.selection: list = []
        self.write_lock = threading.Lock()


class CollabPrimary:
    """Server di collaborazione sul workspace del runtime. `ask(name, machine_id, address)` -> insieme di permessi o None."""

    def __init__(self, runtime, api, host: str = "0.0.0.0", port: int = 0, ask=None, poll_seconds: float = 0.2):
        self.runtime = runtime
        self.api = api
        self.host = host
        self.port = port
        self.ask = ask
        self.poll_seconds = poll_seconds
        self.collaborators: list = []
        self.server: socket.socket | None = None
        self.running = False
        self.flat = flatten(runtime.workspace)
        self.last_status: dict = {}
        self.threads: list = []
        self.stop_event = threading.Event()

    # --- impostazioni ---
    def settings(self) -> dict:
        return self.runtime.workspace.settings["collaboration"]

    def known_entry(self, machine_id: str):
        for entry in self.settings().get("collaborators", []):
            if entry.get("machine_id") == machine_id:
                return entry
        return None

    @staticmethod
    def permissions_of(entry: dict) -> set:
        permissions = set()
        for key in ("view", "edit", "control"):
            if entry.get(key, False) == True:
                permissions.add(key)
        return permissions

    # --- ciclo di vita ---
    def start(self) -> int:
        self.server = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server.bind((self.host, self.port))
        self.server.listen(8)
        self.server.settimeout(0.3)
        self.port = self.server.getsockname()[1]
        self.running = True
        for target in (self._accept_loop, self._poll_loop):
            thread = threading.Thread(target=target, daemon=True)
            thread.start()
            self.threads.append(thread)
        return self.port

    def stop(self) -> None:
        self.running = False
        self.stop_event.set()
        for collaborator in list(self.collaborators):
            try:
                collaborator.connection.close()
            except OSError:
                pass
        if self.server is not None:
            self.server.close()
        for thread in self.threads:
            thread.join(timeout=2.0)

    def _accept_loop(self) -> None:
        while self.running == True:
            try:
                connection, address = self.server.accept()
            except socket.timeout:
                continue
            except OSError:
                return
            thread = threading.Thread(target=self._serve, args=(connection, address), daemon=True)
            thread.start()

    def _poll_loop(self) -> None:
        while self.stop_event.wait(self.poll_seconds) == False:
            self.sync()

    # --- sincronizzazione ---
    def sync(self) -> dict:
        """Confronta il workspace con l'ultimo stato inviato e diffonde le differenze. Ritorna le differenze."""
        with self.runtime.lock:
            current = flatten(self.runtime.workspace)
            changes = diff_flat(self.flat, current)
            self.flat = current
        if len(changes) > 0:
            self.broadcast({"type": "changes", "changes": changes})
        status = self.run_status()
        if status != self.last_status:
            self.last_status = status
            self.broadcast({"type": "status", "status": status})
        return changes

    def run_status(self) -> dict:
        """Playhead e cue attivi sul primary (i cue girano solo li')."""
        with self.runtime.lock:
            playhead = self.runtime.playhead()
            active = [state.cue.unique_id for state in list(self.runtime.states.values()) if self.runtime.is_active(state.cue)]
        return {"playhead": playhead.unique_id if playhead is not None else "", "active": sorted(active)}

    def broadcast(self, message: dict, skip=None) -> None:
        for collaborator in list(self.collaborators):
            if collaborator is skip:
                continue
            if send_line(collaborator.connection, message, collaborator.write_lock) == False:
                self._remove(collaborator)

    def _remove(self, collaborator) -> None:
        if collaborator in self.collaborators:
            self.collaborators.remove(collaborator)
            self.broadcast({"type": "selections", "selections": self.selections()})

    def selections(self) -> dict:
        return {item.name: list(item.selection) for item in self.collaborators}

    # --- connessioni ---
    def _admit(self, hello: dict, address) -> tuple:
        """Ritorna (permessi | None, motivo)."""
        settings = self.settings()
        if settings.get("allow", False) == False:
            return None, "connessione rifiutata: le collaborazioni non sono abilitate"
        machine_id = str(hello.get("machine_id", ""))
        entry = self.known_entry(machine_id)
        if entry is not None:
            permissions = self.permissions_of(entry)
            if "view" not in permissions:
                return None, "permesso di visualizzazione disabilitato"
            return permissions, ""
        if settings.get("ask_before_allowing", True) == True:
            if self.ask is None:
                return None, "accesso negato"
            permissions = self.ask(str(hello.get("name", "")), machine_id, address[0])
            if permissions is None or "view" not in permissions:
                return None, "accesso negato"
        else:
            permissions = set(settings.get("default_permissions", DEFAULT_PERMISSIONS))
        settings.setdefault("collaborators", []).append(
            {"name": str(hello.get("name", "")), "machine_id": machine_id, "view": "view" in permissions,
             "edit": "edit" in permissions, "control": "control" in permissions, "address": address[0]})
        return set(permissions), ""

    def _serve(self, connection: socket.socket, address) -> None:
        collaborator = None
        try:
            lines = read_lines(connection)
            hello = next(lines, None)
            write_lock = threading.Lock()
            if hello is None or hello.get("type") != "hello":
                connection.close()
                return
            permissions, reason = self._admit(hello, address)
            if permissions is None:
                send_line(connection, {"type": "denied", "reason": reason}, write_lock)
                connection.close()
                return
            collaborator = Collaborator(connection, str(hello.get("name", "")), str(hello.get("machine_id", "")), permissions)
            collaborator.write_lock = write_lock
            with self.runtime.lock:
                snapshot = self.runtime.workspace.to_dict()
                snapshot["settings"] = {key: value for key, value in snapshot["settings"].items() if key not in PROTECTED_SETTINGS}
                send_line(connection, {"type": "welcome", "permissions": sorted(permissions), "snapshot": snapshot,
                                       "workspace_id": self.runtime.workspace.workspace_id}, write_lock)
                # l'iscrizione avviene sotto lo stesso lock dello snapshot, cosi' nessuna modifica va persa nel mezzo
                self.collaborators.append(collaborator)
            send_line(connection, {"type": "status", "status": self.run_status()}, write_lock)
            self.broadcast({"type": "selections", "selections": self.selections()})
            for message in lines:
                self._handle(collaborator, message)
        except (OSError, ValueError, StopIteration):
            pass
        finally:
            if collaborator is not None:
                self._remove(collaborator)
            try:
                connection.close()
            except OSError:
                pass

    def _handle(self, collaborator: Collaborator, message: dict) -> None:
        kind = message.get("type")
        if kind == "edit":
            if "edit" not in collaborator.permissions:
                send_line(collaborator.connection, {"type": "rejected", "reason": "Change Rejected"}, collaborator.write_lock)
                return
            with self.runtime.lock:
                apply_changes(self.runtime.workspace, message.get("changes", {}))
                current = flatten(self.runtime.workspace)
                changes = diff_flat(self.flat, current)
                self.flat = current
            if len(changes) > 0:
                self.broadcast({"type": "changes", "changes": changes}, skip=collaborator)
        elif kind == "osc":
            self._osc(collaborator, message)
        elif kind == "select":
            collaborator.selection = list(message.get("ids", []))
            self.broadcast({"type": "selections", "selections": self.selections()})

    def _osc(self, collaborator: Collaborator, message: dict) -> None:
        from .qlab_api import Session
        session = Session()
        session.always_reply = True
        session.permissions[self.runtime.workspace.workspace_id] = set(collaborator.permissions)
        with self.runtime.lock:
            replies = self.api.process(str(message.get("address", "")), list(message.get("args", [])), session, only=self.runtime)
        for reply in replies:
            if reply.get("status") == "denied":
                send_line(collaborator.connection, {"type": "rejected", "reason": "Action Rejected"}, collaborator.write_lock)
        send_line(collaborator.connection, {"type": "reply", "id": message.get("id", ""), "replies": replies},
                  collaborator.write_lock)


class CollabRemote:
    """Client di collaborazione: mantiene una replica del workspace e inoltra modifiche e comandi."""

    def __init__(self, host: str, port: int, name: str, machine_id: str | None = None, on_change=None):
        self.host = host
        self.port = port
        self.name = name
        self.machine_id = machine_id if machine_id is not None else str(uuid.uuid4()).upper()
        self.on_change = on_change
        self.workspace: Workspace | None = None
        self.permissions: set = set()
        self.selections: dict = {}
        self.status: dict = {"playhead": "", "active": []}
        self.rejections: list = []
        self.replies: dict = {}
        self.denied_reason = ""
        self.lock = threading.RLock()
        self.write_lock = threading.Lock()
        self.connection: socket.socket | None = None
        self.flat: dict | None = None
        self.thread: threading.Thread | None = None
        self.connected = threading.Event()
        self.finished = threading.Event()

    def connect(self, timeout: float = 5.0) -> bool:
        self.connection = socket.create_connection((self.host, self.port), timeout=timeout)
        self.connection.settimeout(None)
        send_line(self.connection, {"type": "hello", "name": self.name, "machine_id": self.machine_id}, self.write_lock)
        self.thread = threading.Thread(target=self._receive, daemon=True)
        self.thread.start()
        self.connected.wait(timeout)
        return self.workspace is not None

    def close(self) -> None:
        if self.connection is not None:
            try:
                self.connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            self.connection.close()
        if self.thread is not None:
            self.thread.join(timeout=2.0)

    def _receive(self) -> None:
        for message in read_lines(self.connection):
            kind = message.get("type")
            if kind == "welcome":
                with self.lock:
                    self.permissions = set(message.get("permissions", []))
                    self.workspace = Workspace.from_dict(message["snapshot"])
                    self.flat = flatten(self.workspace)
                self.connected.set()
            elif kind == "denied":
                self.denied_reason = str(message.get("reason", ""))
                self.connected.set()
                break
            elif kind == "changes":
                with self.lock:
                    apply_changes(self.workspace, message["changes"])
                    merge_flat(self.flat, message["changes"])
                if self.on_change is not None:
                    self.on_change()
            elif kind == "selections":
                self.selections = message.get("selections", {})
            elif kind == "status":
                self.status = message.get("status", {})
                if self.on_change is not None:
                    self.on_change()
            elif kind == "rejected":
                self.rejections.append(str(message.get("reason", "")))
            elif kind == "reply":
                self.replies[message.get("id", "")] = message.get("replies", [])
        self.finished.set()
        self.connected.set()

    # --- invio ---
    def push_local_changes(self) -> dict:
        """Invia al primary le modifiche fatte alla replica locale (serve il permesso edit)."""
        with self.lock:
            current = flatten(self.workspace)
            changes = diff_flat(self.flat, current)
            if len(changes) == 0:
                return {}
            if "edit" not in self.permissions:
                self.rejections.append("Change Rejected")
                apply_back = diff_flat(current, self.flat)
                apply_changes(self.workspace, apply_back)
                return {}
            self.flat = current
        send_line(self.connection, {"type": "edit", "changes": changes}, self.write_lock)
        return changes

    def send_osc(self, address: str, args: list | None = None, wait: float = 3.0):
        identifier = str(uuid.uuid4())
        send_line(self.connection, {"type": "osc", "id": identifier, "address": address, "args": args or []}, self.write_lock)
        deadline = threading.Event()
        elapsed = 0.0
        while identifier not in self.replies and elapsed < wait:
            deadline.wait(0.01)
            elapsed = elapsed + 0.01
        return self.replies.pop(identifier, None)

    def select(self, ids: list) -> None:
        send_line(self.connection, {"type": "select", "ids": list(ids)}, self.write_lock)
