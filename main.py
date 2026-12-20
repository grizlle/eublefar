import sys
import glob
import math
import random
import traceback
import os
from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPixmap, QPainter, QColor, QRegion, QCursor, QTransform
from PySide6.QtWidgets import QApplication, QWidget, QMenu


IS_MAC = sys.platform == "darwin"
IS_WIN = sys.platform == "win32"


def log_path() -> Path:
    if IS_MAC:
        return Path.home() / "Library" / "Logs" / "Eublefar.log"
    if IS_WIN:
        base = Path(os.environ.get("LOCALAPPDATA", Path.home()))
        return base / "Eublefar" / "Eublefar.log"
    return Path.home() / "Eublefar.log"


LOG_FILE = log_path()


def log_error(msg: str):
    try:
        LOG_FILE.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG_FILE, "a", encoding="utf-8") as f:
            f.write(msg + "\n")
    except OSError:
        pass
    print(msg)


def resource_path(*parts) -> Path:
    """Путь к файлам и в обычном запуске, и внутри PyInstaller-сборки."""
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return base.joinpath(*parts)


SPRITE_DIR = resource_path("sprites")
SIZE = 200
LOGIC_MS = 16
BRAIN_MS = 200
ANIMS = ("walk", "run", "idle", "blink", "turn", "jump")

WALK_SPEED = 1.1
RUN_SPEED = 3.0
GRAVITY = 0.9
JUMP_MS = 750
JUMP_HEIGHT = 45
TURN_MS = 450
BLINK_MS = 300
FRAME_MS = {"walk": 130, "run": 80, "idle": 220}

FLEE_DIST = 130
FLEE_COOLDOWN_MS = 4000
PLACEHOLDER_COLOR = "#639922"


def load_frames(prefix: str) -> list[QPixmap]:
    frames = []
    for path in sorted(glob.glob(str(SPRITE_DIR / f"{prefix}_*.png"))):
        pm = QPixmap(path)
        if not pm.isNull():
            frames.append(pm.scaled(SIZE, SIZE, Qt.KeepAspectRatio,
                                    Qt.SmoothTransformation))
    return frames


def placeholder() -> list[QPixmap]:
    """Заглушка, если спрайтов ещё нет."""
    pm = QPixmap(SIZE, SIZE)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(PLACEHOLDER_COLOR))
    k = SIZE / 128
    p.drawEllipse(int(20 * k), int(50 * k), int(80 * k), int(40 * k))
    p.drawEllipse(int(88 * k), int(42 * k), int(26 * k), int(26 * k))
    p.end()
    return [pm]


def make_timer(parent, interval_ms, slot) -> QTimer:
    t = QTimer(parent)
    t.setInterval(interval_ms)
    t.timeout.connect(slot)
    t.start()
    return t


class Lizard(QWidget):
    def __init__(self):
        super().__init__()
        flags = Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
        if IS_WIN:
            flags |= Qt.Tool                    # без кнопки на панели задач
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(SIZE, SIZE)

        self.frames = {name: load_frames(name) or placeholder()
                       for name in ANIMS}

        screen = QApplication.primaryScreen().availableGeometry()
        self.min_x = screen.left()
        self.max_x = screen.right() - SIZE + 1
        self.ground_y = screen.bottom() - SIZE + 1

        self.x = float((self.min_x + self.max_x) // 2)
        self.y = float(self.ground_y)
        self.vy = 0.0
        self.facing = 1

        self.state = "idle"
        self.state_t = 0.0
        self.state_len = random.randint(1500, 4000)
        self.frame_idx = 0
        self.anim_acc = 0.0

        self.target_x = None
        self.next_state = "idle"
        self.jump_start = self.x
        self.jump_dx = 0.0
        self.flee_cooldown = 0.0

        self.drag_offset = None
        self._key = None
        self._pm = None

        self.place()
        self.refresh()

        self.logic = make_timer(self, LOGIC_MS, self.tick)
        self.brain = make_timer(self, BRAIN_MS, self.think)

    # ---------- утилиты ----------

    def clamp_x(self, value: float) -> float:
        return min(max(value, self.min_x), self.max_x)

    def place(self):
        self.move(int(round(self.x)), int(round(self.y)))

    def set_state(self, state: str, length: int | None = None):
        self.state = state
        self.state_t = 0.0
        self.frame_idx = 0
        self.anim_acc = 0.0
        self.state_len = length if length is not None else random.randint(1500, 4000)
        if state == "jump":
            self.jump_start = self.x

    def begin(self, next_state: str, direction: int):
        """Если нужно развернуться, сначала turn, потом next_state."""
        if direction != self.facing:
            self.next_state = next_state
            self.set_state("turn")
        else:
            self.set_state(next_state)

    # ---------- решения ----------

    def think(self):
        self.flee_cooldown = max(0.0, self.flee_cooldown - BRAIN_MS)
        if self.drag_offset is not None or self.state in ("fall", "jump", "turn"):
            return

        cursor = QCursor.pos()
        dx = cursor.x() - (self.x + SIZE / 2)
        dy = cursor.y() - (self.y + SIZE / 2)

        if (math.hypot(dx, dy) < FLEE_DIST and self.flee_cooldown == 0
                and self.state in ("idle", "walk", "blink")):
            self.flee(1 if dx < 0 else -1)
            self.flee_cooldown = FLEE_COOLDOWN_MS
            return

        if self.state == "idle":
            if random.random() < 0.05:
                self.set_state("blink", BLINK_MS)
            elif abs(dx) < 300 and abs(dy) < 200 and random.random() < 0.15:
                direction = 1 if dx > 0 else -1
                if direction != self.facing:
                    self.begin("idle", direction)

    def choose_activity(self):
        roll = random.random()
        if roll < 0.45:
            direction = random.choice((-1, 1))
            self.target_x = self.clamp_x(self.x + direction * random.randint(120, 500))
            self.begin("walk", direction)
        elif roll < 0.55:
            direction = random.choice((-1, 1))
            self.target_x = self.clamp_x(self.x + direction * random.randint(200, 450))
            self.begin("run", direction)
        elif roll < 0.68:
            direction = random.choice((-1, 1))
            target = self.clamp_x(self.x + direction * random.randint(60, 120))
            self.jump_dx = target - self.x
            self.begin("jump", direction)
        else:
            self.set_state("idle", random.randint(2500, 6000))

    def flee(self, direction: int):
        target = self.clamp_x(self.x + direction * random.randint(250, 400))
        if abs(target - self.x) < 40:
            direction = -direction
            target = self.clamp_x(self.x + direction * random.randint(250, 400))
        self.target_x = target
        self.begin("run", direction)

    # ---------- шаги состояний ----------

    def tick(self):
        if self.drag_offset is not None:
            return
        self.state_t += LOGIC_MS
        self.advance_animation()

        if self.state == "walk":
            self.walk_step(WALK_SPEED)
        elif self.state == "run":
            self.walk_step(RUN_SPEED)
        elif self.state == "jump":
            self.jump_step()
        elif self.state == "fall":
            self.fall_step()
        elif self.state == "blink" and self.state_t >= BLINK_MS:
            self.set_state("idle")
        elif self.state == "turn" and self.state_t >= TURN_MS:
            self.facing = -self.facing
            self.set_state(self.next_state)
        elif self.state == "idle" and self.state_t >= self.state_len:
            self.choose_activity()

        self.place()
        self.refresh()

    def walk_step(self, speed: float):
        if self.target_x is None:
            self.set_state("idle")
            return
        dx = self.target_x - self.x
        if abs(dx) <= speed:
            was_running = self.state == "run"
            self.x = float(self.target_x)
            self.target_x = None
            self.set_state("idle", random.randint(3000, 6000) if was_running else None)
            return
        self.x = self.clamp_x(self.x + math.copysign(speed, dx))

    def jump_step(self):
        p = self.state_t / JUMP_MS
        if p >= 1:
            self.x = self.clamp_x(self.jump_start + self.jump_dx)
            self.y = float(self.ground_y)
            self.set_state("idle")
            return
        self.x = self.clamp_x(self.jump_start + self.jump_dx * p)
        self.y = self.ground_y - 4 * JUMP_HEIGHT * p * (1 - p)

    def fall_step(self):
        self.vy += GRAVITY
        self.y += self.vy
        if self.y >= self.ground_y:
            self.y = float(self.ground_y)
            self.vy = 0.0
            self.set_state("idle")

    def advance_animation(self):
        if self.state == "fall":
            return
        n = len(self.frames[self.state])
        if self.state in FRAME_MS:
            self.anim_acc += LOGIC_MS
            if self.anim_acc >= FRAME_MS[self.state]:
                self.anim_acc -= FRAME_MS[self.state]
                self.frame_idx = (self.frame_idx + 1) % n
        else:
            duration = {"blink": BLINK_MS, "turn": TURN_MS, "jump": JUMP_MS}[self.state]
            self.frame_idx = min(n - 1, int(self.state_t / duration * n))

    # ---------- отрисовка и маска ----------

    def current_pixmap(self) -> QPixmap:
        if self.state == "fall":
            src = self.frames["jump"][-1]
        else:
            frames = self.frames[self.state]
            src = frames[min(self.frame_idx, len(frames) - 1)]

        key = (id(src), self.facing)
        if key != self._key:
            self._key = key
            pm = src.transformed(QTransform().scale(-1, 1)) if self.facing < 0 else src
            self._pm = pm
            self.setMask(QRegion(pm.mask()))
        return self._pm

    def refresh(self):
        self.current_pixmap()
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        p.drawPixmap(0, 0, self.current_pixmap())
        p.end()

    # ---------- мышь ----------

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.drag_offset = e.globalPosition().toPoint() - self.pos()
            self.set_state("idle", 999999)

    def mouseMoveEvent(self, e):
        if self.drag_offset is not None:
            p = e.globalPosition().toPoint() - self.drag_offset
            self.x, self.y = float(p.x()), float(p.y())
            self.move(p)

    def mouseReleaseEvent(self, e):
        if self.drag_offset is None:
            return
        self.drag_offset = None
        self.x = self.clamp_x(self.x)
        if self.y < self.ground_y:
            self.vy = 0.0
            self.set_state("fall")
        else:
            self.y = float(self.ground_y)
            self.set_state("idle")
        self.place()
        self.refresh()

    def contextMenuEvent(self, e):
        menu = QMenu(self)
        menu.addAction("Выход", QApplication.quit)
        menu.exec(e.globalPos())


def setup_macos(widget: QWidget):
    """Окно поверх полноэкранных приложений, без иконки в Dock. Только macOS."""
    try:
        import AppKit
        import objc
    except Exception as e:
        log_error(f"[macOS] pyobjc не импортируется: {e!r}")
        return

    ns_window = objc.objc_object(c_void_p=int(widget.winId())).window()
    if ns_window is None:
        QTimer.singleShot(300, lambda: setup_macos(widget))
        return

    AppKit.NSApplication.sharedApplication().setActivationPolicy_(
        AppKit.NSApplicationActivationPolicyAccessory
    )
    ns_window.setLevel_(AppKit.NSStatusWindowLevel)
    ns_window.setCollectionBehavior_(
        AppKit.NSWindowCollectionBehaviorCanJoinAllSpaces
        | AppKit.NSWindowCollectionBehaviorFullScreenAuxiliary
        | AppKit.NSWindowCollectionBehaviorStationary
        | AppKit.NSWindowCollectionBehaviorIgnoresCycle
    )
    ns_window.setHasShadow_(False)
    ns_window.setOpaque_(False)
    ns_window.setBackgroundColor_(AppKit.NSColor.clearColor())


def main():
    app = QApplication(sys.argv)
    lizard = Lizard()
    lizard.show()
    if IS_MAC:
        QTimer.singleShot(0, lambda: setup_macos(lizard))
    sys.exit(app.exec())


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log_error("[ошибка]\n" + traceback.format_exc())
        raise