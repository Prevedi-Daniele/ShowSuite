"""NDI: uscita delle route video e ingresso come sorgente dei cue Camera (manuale QLab 5, 6.6 Using NDI).

NDI e' un SDK proprietario: qui si usa la libreria opzionale `cyndilib` (extra `ndi`, richiede il runtime NDI installato).
NON PROVATO con NDI reale ne' con altre macchine: l'uso di cyndilib in `CyndilibBackend` e' scritto dalla documentazione
della libreria e puo' richiedere correzioni; la logica sopra (selezione route, cache dei sender, ingresso) e' invece
testata con un backend finto. Il backend si puo' sostituire (`NdiSink(backend=...)`)."""
from __future__ import annotations

import time

import numpy as np

from .video import FrameSink


class NdiUnavailable(Exception):
    pass


class CyndilibBackend:
    """Backend reale basato su cyndilib. Crea un sender per nome; cerca e riceve le sorgenti NDI della rete."""

    def __init__(self):
        try:
            import cyndilib
        except ImportError as error:
            raise NdiUnavailable("cyndilib non installato (pip install showsuite[ndi]) o runtime NDI assente: " + str(error))
        self.module = cyndilib

    def open_sender(self, name: str, width: int, height: int, frame_rate: float = 30.0):
        from fractions import Fraction
        from cyndilib.sender import Sender
        from cyndilib.video_frame import VideoSendFrame
        from cyndilib.wrapper.ndi_structs import FourCC
        sender = Sender(name)
        video_frame = VideoSendFrame()
        video_frame.set_resolution(width, height)
        video_frame.set_frame_rate(Fraction(int(round(frame_rate)), 1))
        video_frame.set_fourcc(FourCC.RGBA)
        sender.set_video_frame(video_frame)
        sender.open()
        return sender

    def send(self, sender, frame: np.ndarray) -> None:
        sender.write_video(np.ascontiguousarray(frame, dtype=np.uint8).ravel())

    def close_sender(self, sender) -> None:
        sender.close()

    def list_sources(self) -> list:
        from cyndilib.finder import Finder
        finder = Finder()
        finder.open()
        finder.wait_for_sources(2.0)
        names = [source.name for source in finder]
        finder.close()
        return names

    def open_receiver(self, source_name: str):
        from cyndilib.finder import Finder
        from cyndilib.receiver import Receiver, ReceiveFrameType
        from cyndilib.video_frame import VideoRecvFrame
        finder = Finder()
        finder.open()
        finder.wait_for_sources(2.0)
        source = finder.get_source(source_name)
        if source is None:
            finder.close()
            raise NdiUnavailable("sorgente NDI non trovata: " + source_name)
        receiver = Receiver(color_format=None)
        video_frame = VideoRecvFrame()
        receiver.set_video_frame(video_frame)
        receiver.set_source(source)
        return {"receiver": receiver, "frame": video_frame, "finder": finder, "type": ReceiveFrameType.recv_video}

    def receive(self, handle):
        handle["receiver"].receive(handle["type"])
        frame = handle["frame"]
        array = frame.get_array()
        width, height = frame.xres, frame.yres
        if width == 0 or height == 0:
            return None
        return np.asarray(array, dtype=np.uint8).reshape(height, width, -1)

    def close_receiver(self, handle) -> None:
        handle["finder"].close()


class NdiSink(FrameSink):
    """Invia ai sender NDI solo le route con `"output": "ndi"` (il nome NDI e' il nome della route)."""

    def __init__(self, workspace, backend=None):
        self.workspace = workspace
        self.backend = backend if backend is not None else CyndilibBackend()
        self.senders: dict = {}
        self.sizes: dict = {}

    def is_ndi_route(self, route_name: str) -> bool:
        for route in self.workspace.patches.get("video_route", []):
            if route.get("name") == route_name:
                return route.get("output", "") == "ndi"
        return False

    def send(self, route_name: str, frame: np.ndarray) -> None:
        if self.is_ndi_route(route_name) == False:
            return
        size = (frame.shape[1], frame.shape[0])
        if route_name in self.senders and self.sizes[route_name] != size:
            self.backend.close_sender(self.senders.pop(route_name))
        if route_name not in self.senders:
            self.senders[route_name] = self.backend.open_sender(route_name, size[0], size[1])
            self.sizes[route_name] = size
        self.backend.send(self.senders[route_name], frame)

    def close(self) -> None:
        for sender in self.senders.values():
            self.backend.close_sender(sender)
        self.senders.clear()
        self.sizes.clear()


class CompositeSink(FrameSink):
    """Inoltra ogni frame a piu' sink."""

    def __init__(self, sinks: list):
        self.sinks = sinks

    def send(self, route_name: str, frame: np.ndarray) -> None:
        for sink in self.sinks:
            sink.send(route_name, frame)


class NdiReceiverSource:
    """Sorgente di frame RGBA da una sorgente NDI (per i cue Camera con patch di tipo ndi)."""

    def __init__(self, source_name: str, backend=None):
        self.backend = backend if backend is not None else CyndilibBackend()
        self.handle = self.backend.open_receiver(source_name)
        self.last_frame: np.ndarray | None = None
        self.last_time = 0.0

    def latest(self) -> np.ndarray | None:
        frame = self.backend.receive(self.handle)
        if frame is not None:
            if frame.shape[2] == 3:
                alpha = np.full(frame.shape[:2] + (1,), 255, dtype=np.uint8)
                frame = np.concatenate([frame, alpha], axis=2)
            self.last_frame = frame
            self.last_time = time.monotonic()
        return self.last_frame

    def release(self) -> None:
        self.backend.close_receiver(self.handle)


def list_sources(backend=None) -> list:
    """Nomi delle sorgenti NDI visibili in rete (lista vuota se NDI non e' disponibile)."""
    try:
        return (backend if backend is not None else CyndilibBackend()).list_sources()
    except NdiUnavailable:
        return []
