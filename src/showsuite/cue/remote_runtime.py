"""Runtime di un collaboratore remoto: i cue NON girano qui. Lo stato (playhead, cue attivi) arriva dal primary e i
comandi di avvio/stop/GO/panic/playhead vengono inoltrati via OSC con i permessi del collaboratore.
Limiti: lo stato per-cue (tempo trascorso, avanzamento) non e' replicato, solo "attivo / non attivo" e il playhead."""
from __future__ import annotations

from .engine import ManualClock, Runtime


class RemoteRuntime(Runtime):
    def __init__(self, workspace, remote):
        self.remote = remote
        self.forwarding = False
        super().__init__(workspace, ManualClock(), check_files=False)
        self.forwarding = True

    # --- stato dal primary ---
    def playhead(self, container=None):
        identifier = self.remote.status.get("playhead", "")
        found = self.workspace.find_by_id(identifier) if identifier != "" else None
        if found is not None and (container is None or found.root_list() is container):
            return found
        return super().playhead(container)

    def is_active(self, cue) -> bool:
        return cue.unique_id in self.remote.status.get("active", [])

    def active_cues(self) -> list:
        found = []
        for identifier in self.remote.status.get("active", []):
            cue = self.workspace.find_by_id(identifier)
            if cue is not None:
                found.append(cue)
        return found

    def update(self) -> None:
        return None

    # --- comandi inoltrati ---
    def _send(self, address: str) -> bool:
        if self.forwarding == False:
            return False
        replies = self.remote.send_osc(address, [])
        return replies is not None and len(replies) > 0 and replies[0].get("status") == "ok"

    def go(self, container=None, origin: str = "go", ignore_min_go_time: bool = False, audition: bool = False) -> bool:
        return self._send("/go")

    def start_cue(self, cue, origin: str = "start", preview: bool = False, audition: bool = False) -> bool:
        return self._send("/cue_id/%s/start" % cue.unique_id)

    def stop_cue(self, cue, hard: bool = False) -> None:
        if cue is None:
            self._send("/stop")
        else:
            self._send("/cue_id/%s/%s" % (cue.unique_id, "hardStop" if hard == True else "stop"))

    def hard_stop_all(self, announce: bool = True) -> None:
        self._send("/hardStop")

    def reset_workspace(self, load: bool = True) -> None:
        self._send("/reset")

    def set_playhead(self, cue, container=None) -> None:
        if cue is not None:
            self._send("/playheadID/%s" % cue.unique_id)

    def set_selection(self, cues: list) -> None:
        super().set_selection(cues)
        self.remote.select([cue.unique_id for cue in cues])
