"""Uscita video a schermo intero su un monitor o proiettore.

Una route con output `screen:N` (N = numero del monitor da 1, come nell'elenco dei monitor del sistema) mostra il suo
fotogramma in una finestra senza bordi a tutto schermo su quel monitor. Se il monitor non esiste la finestra non si apre
e l'errore e' elencato in `errors`. NON provato con proiettori reali o piu' monitor."""
from __future__ import annotations

import numpy as np
from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QGuiApplication, QImage, QPainter
from PySide6.QtWidgets import QWidget


def screen_number(route: dict) -> int | None:
    """Numero (da 1) del monitor di una route con output `screen:N` (oppure `screen` = 1); None se non e' un'uscita a schermo."""
    output = str(route.get("output", "")).strip().lower()
    if output == "screen":
        return 1
    if output.startswith("screen:"):
        try:
            return max(1, int(output.split(":", 1)[1]))
        except ValueError:
            return None
    return None


class VideoOutputWindow(QWidget):
    def __init__(self, route_name: str):
        super().__init__(None, Qt.Window | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.route_name = route_name
        self.image: QImage | None = None
        self._buffer = None
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setCursor(Qt.BlankCursor)
        self.setStyleSheet("background: black;")
        self.setWindowTitle("Uscita " + route_name)

    def show_frame(self, frame: np.ndarray) -> None:
        """Mostra un fotogramma RGBA (altezza, larghezza, 4)."""
        self._buffer = np.ascontiguousarray(frame, dtype=np.uint8)
        height, width = self._buffer.shape[:2]
        self.image = QImage(self._buffer.data, width, height, width * 4, QImage.Format_RGBA8888)
        self.update()

    def place_on_screen(self, screen) -> None:
        self.setGeometry(screen.geometry())
        self.show()
        handle = self.windowHandle()
        if handle is not None:
            handle.setScreen(screen)
        self.setGeometry(screen.geometry())
        self.showFullScreen()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.fillRect(self.rect(), Qt.black)
        if self.image is None:
            return
        scale = min(self.width() / self.image.width(), self.height() / self.image.height())
        target_width = int(self.image.width() * scale)
        target_height = int(self.image.height() * scale)
        target = QRect((self.width() - target_width) // 2, (self.height() - target_height) // 2, target_width, target_height)
        painter.drawImage(target, self.image)


class ScreenOutputs:
    """Apre, aggiorna e chiude le finestre a schermo intero secondo le route del workspace."""

    def __init__(self):
        self.windows: dict = {}
        self.errors: list = []

    def update(self, routes: list, frames: dict) -> None:
        wanted = {}
        for route in routes:
            number = screen_number(route)
            if number is not None:
                wanted[route["name"]] = number
        for name in list(self.windows):
            if name not in wanted:
                self.windows.pop(name).close()
        screens = QGuiApplication.screens()
        for name, number in wanted.items():
            if number > len(screens):
                message = "monitor %d non trovato per la route %s (disponibili: %d)" % (number, name, len(screens))
                if message not in self.errors:
                    self.errors.append(message)
                continue
            window = self.windows.get(name)
            if window is None:
                window = VideoOutputWindow(name)
                self.windows[name] = window
                window.place_on_screen(screens[number - 1])
            if name in frames:
                window.show_frame(frames[name])

    def close_all(self) -> None:
        for window in self.windows.values():
            window.close()
        self.windows.clear()
