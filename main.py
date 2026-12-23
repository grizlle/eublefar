import sys
import os
import glob
import math
import random
import time
import traceback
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
        base = Path(os.environ.get("LOCALAPPDATA", str(Path.home())))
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
    base = Path(getattr(sys, "_MEIPASS", Path(__file__).parent))
    return base.joinpath(*parts)


SPRITE_DIR = resource_path("sprites")
SIZE = 200
FOOT = 9                            # пустое поле снизу спрайта, лапы на SIZE - FOOT
LOGIC_MS = 16
BRAIN_MS = 200
ANIMS = ("walk", "run", "idle", "blink", "turn", "jump", "curl")

WALK_SPEED = 1.1
RUN_SPEED = 3.0
GRAVITY = 0.9
JUMP_MS = 750
JUMP_HEIGHT = 45
TURN_MS = 450
BLINK_MS = 300
WALK_TIMEOUT_MS = 8000
FRAME_MS = {"walk": 130, "run": 80, "idle": 220}
DURATIONS = {"blink": BLINK_MS, "turn": TURN_MS, "jump": JUMP_MS}

CURL_MS = 1000                      # длительность укладки и побудки

SCENE_W = 300                        # базовая ширина сцены стола, как в split_sprites.py
SCENE_MARGIN = 20                   # отступ сцены от правого края экрана
TYPE_FRAME_MS = 180                 # скорость смены кадров печатания
TYPE_TRIGGER_S = 1.5                # нажатие за это время — ящерица идёт к столу
TYPE_IDLE_S = 5.0                  # столько без нажатий — она уходит со стола

FLEE_DIST = 130
FLEE_COOLDOWN_MS = 4000
RUG_SIZE = (170, 40)

# Масштаб ящерицы на полу (1.0 — как сейчас). Для каждой анимации можно свой.
SPRITE_SCALE = {"curl": 0.7, "walk": 1.0, "run": 1.0, "idle": 1.0,
                "blink": 1.0, "turn": 1.0, "jump": 1.0}
# Масштаб всей сцены со столом (стол и ящерица уменьшаются вместе)
SCENE_SCALE = 0.6

PLACEHOLDER_COLOR = "#639922"


def scale_about_feet(pm: QPixmap, k: float) -> QPixmap:
    """Масштабирует спрайт, сохраняя положение лап на линии пола."""
    size = max(1, round(SIZE * k))
    sp = pm.scaled(size, size, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    canvas = QPixmap(SIZE, SIZE)
    canvas.fill(Qt.transparent)
    p = QPainter(canvas)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    bottom = SIZE - FOOT + FOOT * k
    p.drawPixmap(round((SIZE - sp.width()) / 2), round(bottom - sp.height()), sp)
    p.end()
    return canvas


def load_frames(prefix: str) -> list:
    k = SPRITE_SCALE.get(prefix, 1.0)
    frames = []
    for path in sorted(glob.glob(str(SPRITE_DIR / f"{prefix}_*.png"))):
        pm = QPixmap(path)
        if pm.isNull():
            continue
        pm = pm.scaled(SIZE, SIZE, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        if k != 1.0:
            pm = scale_about_feet(pm, k)
        frames.append(pm)
    return frames


def load_scene_frames(prefix: str) -> list:
    width = max(1, round(SCENE_W * SCENE_SCALE))
    frames = []
    for path in sorted(glob.glob(str(SPRITE_DIR / f"{prefix}_*.png"))):
        pm = QPixmap(path)
        if not pm.isNull():
            frames.append(pm.scaledToWidth(width, Qt.SmoothTransformation))
    return frames


def placeholder() -> list:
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


def draw_rug(size) -> QPixmap:
    w, h = size
    pm = QPixmap(w, h)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor("#D9825B"))
    p.drawRoundedRect(0, 24, w, h - 24, 8, 8)
    p.setBrush(QColor("#F2C18D"))
    p.drawRoundedRect(10, 27, w - 20, 4, 2, 2)
    p.end()
    return pm


def load_prop(name: str, size, fallback) -> QPixmap:
    pm = QPixmap(str(resource_path("sprites", "props", f"{name}.png")))
    if pm.isNull():
        return fallback(size)
    return pm.scaled(size[0], size[1], Qt.IgnoreAspectRatio, Qt.SmoothTransformation)


def make_timer(parent, interval_ms, slot) -> QTimer:
    t = QTimer(parent)
    t.setInterval(interval_ms)
    t.timeout.connect(slot)
    t.start()
    return t


def sgn(value: float, default: int) -> int:
    if value > 0:
        return 1
    if value < 0:
        return -1
    return default


def frame_group(state: str) -> str:
    """Какой набор кадров использовать для состояния."""
    if state in ("curl", "sleep", "wake"):
        return "curl"
    if state == "type":
        return "idle"
    return state


def window_flags():
    flags = Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint
    if IS_WIN:
        flags |= Qt.Tool
    return flags


class Prop(QWidget):
    """Коврик: клики проходят мимо прозрачных мест."""

    def __init__(self, pm: QPixmap, x: float, y: float):
        super().__init__()
        self.setWindowFlags(window_flags())
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.pm = pm
        self.setFixedSize(pm.size())
        self.setMask(QRegion(pm.mask()))
        self.move(int(round(x)), int(round(y)))

    def paintEvent(self, _):
        p = QPainter(self)
        p.drawPixmap(0, 0, self.pm)
        p.end()


class DeskScene(QWidget):
    """Сцена со столом и печатающей ящерицей. Кадры type_* уже содержат стол."""

    def __init__(self, frames: list, on_click, x: int, y: int):
        super().__init__()
        self.setWindowFlags(window_flags())
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.frames = frames
        self.on_click = on_click
        self.idx = 0
        self.acc = 0.0
        self.mac_done = False
        self.setFixedSize(frames[0].size())
        self.move(int(x), int(y))
        self._apply()

    def reset(self):
        self.idx = 0
        self.acc = 0.0
        self._apply()

    def step(self, ms: float):
        self.acc += ms
        if self.acc >= TYPE_FRAME_MS:
            self.acc -= TYPE_FRAME_MS
            self.idx = (self.idx + 1) % len(self.frames)
            self._apply()

    def _apply(self):
        pm = self.frames[self.idx]
        self.setMask(QRegion(pm.mask()))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.drawPixmap(0, 0, self.frames[self.idx])
        p.end()

    def mousePressEvent(self, e):
        if e.button() == Qt.LeftButton:
            self.on_click()


class Lizard(QWidget):
    def __init__(self):
        super().__init__()
        self.setWindowFlags(window_flags())
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setFixedSize(SIZE, SIZE)

        self.frames = {name: load_frames(name) for name in ANIMS}
        for name in ANIMS:
            if not self.frames[name]:
                self.frames[name] = placeholder()

        n_curl = len(self.frames["curl"])
        self.curl_seq = list(range(n_curl))
        self.wake_seq = list(reversed(self.curl_seq))
        self.sleep_frame = n_curl - 1       # последний кадр curl — свернулась, глаза закрыты

        geo = QApplication.primaryScreen().availableGeometry()
        self.min_x = geo.left()
        self.max_x = geo.right() - SIZE + 1
        self.ground_y = geo.bottom() - SIZE + 1

        rug_pm = load_prop("rug", RUG_SIZE, draw_rug)
        rug_x = geo.left() + 30
        rug_y = geo.bottom() + 1 - RUG_SIZE[1]
        self.rug_stand = self.clamp_x(rug_x + RUG_SIZE[0] / 2 - SIZE / 2)
        self.props = [Prop(rug_pm, rug_x, rug_y)]

        scene_frames = load_scene_frames("type")
        self.scene = None
        if scene_frames:
            sw, sh = scene_frames[0].width(), scene_frames[0].height()
            sx = geo.right() + 1 - sw - SCENE_MARGIN
            sy = geo.bottom() + 1 - sh
            self.scene = DeskScene(scene_frames, self.on_scene_click, sx, sy)
            # Ящерица подходит к левому краю сцены и на время печатания исчезает
            self.desk_stand = self.clamp_x(sx - SIZE + 20)
        else:
            self.desk_stand = self.clamp_x(geo.right() - SIZE - 40)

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
        self.goal = None                    # None, "rug" или "desk"
        self.jump_start = self.x
        self.jump_start_y = self.y
        self.jump_dx = 0.0
        self.jump_dy = 0.0
        self.flee_cooldown = 0.0
        self.last_cursor = None

        self.last_key = 0.0
        self.kb_listener = None

        self.drag_offset = None
        self.dragging = False
        self.press_pos = None
        self._key = None
        self._pm = None

        self.place()
        self.refresh()

        self.logic = make_timer(self, LOGIC_MS, self.tick)
        self.brain = make_timer(self, BRAIN_MS, self.think)
        self.start_keyboard()

    # ---------- геометрия ----------

    def clamp_x(self, value: float) -> float:
        return min(max(value, self.min_x), self.max_x)

    def place(self):
        self.move(int(round(self.x)), int(round(self.y)))

    # ---------- клавиатура ----------

    def start_keyboard(self):
        try:
            from pynput import keyboard
            self.kb_listener = keyboard.Listener(on_press=self._on_key)
            self.kb_listener.daemon = True
            self.kb_listener.start()
        except Exception as e:
            log_error(f"[клавиатура] не удалось подключить pynput: {e!r}")

    def _on_key(self, _key):
        # Содержимое клавиш не сохраняем, только время последнего нажатия
        self.last_key = time.monotonic()

    # ---------- состояния ----------

    def set_state(self, state: str, length: int | None = None):
        self.state = state
        self.state_t = 0.0
        self.anim_acc = 0.0
        self.state_len = length if length is not None else random.randint(1500, 4000)
        if state == "curl":
            self.frame_idx = self.curl_seq[0]
        elif state == "wake":
            self.frame_idx = self.wake_seq[0]
        elif state == "sleep":
            self.frame_idx = self.sleep_frame
        else:
            self.frame_idx = 0
        if state == "jump":
            self.jump_start = self.x
            self.jump_start_y = self.y

    def begin(self, next_state: str, direction: int):
        if direction != self.facing:
            self.next_state = next_state
            self.set_state("turn")
        else:
            self.set_state(next_state)

    def walk_to(self, tx: float, kind: str):
        if self.target_x == tx and (self.state == kind or
                                    (self.state == "turn" and self.next_state == kind)):
            return
        self.target_x = tx
        self.begin(kind, sgn(tx - self.x, self.facing))

    def begin_jump(self, dx: float, direction: int, arc: float):
        self.jump_dx = dx
        self.jump_dy = 0.0
        self.facing = sgn(dx, direction)
        self.set_state("jump")

    def land_jump(self):
        self.x = self.clamp_x(self.jump_start + self.jump_dx)
        self.y = float(self.ground_y)
        self.settle()

    def jump_step(self):
        p = self.state_t / JUMP_MS
        if p >= 1:
            self.land_jump()
            return
        self.x = self.clamp_x(self.jump_start + self.jump_dx * p)
        self.y = self.ground_y - 4 * JUMP_HEIGHT * p * (1 - p)

    def fall_step(self):
        self.vy += GRAVITY
        self.y += self.vy
        if self.y >= self.ground_y:
            self.y = float(self.ground_y)
            self.vy = 0.0
            self.settle()

    def settle(self):
        if self.goal:
            self.route()
        else:
            self.set_state("idle")

    def route(self):
        if self.state in ("jump", "fall", "turn", "type"):
            return

        if self.goal == "desk":
            if self.scene is None:
                self.goal = None
                return
            if abs(self.x - self.desk_stand) < 3:
                self.x = float(self.desk_stand)
                self.enter_scene()
                return
            self.walk_to(self.desk_stand, "run")
            return

        if self.goal == "rug":
            if abs(self.x - self.rug_stand) < 3:
                self.x = float(self.rug_stand)
                self.goal = None
                self.target_x = None
                self.set_state("curl")
                return
            self.walk_to(self.rug_stand, "walk")

    def enter_scene(self):
        """Ящерица «садится за стол»: прячется, показывается сцена с печатанием."""
        self.goal = None
        self.target_x = None
        self.state = "type"
        self.state_t = 0.0
        self.y = float(self.ground_y)
        self.hide()
        self.scene.reset()
        self.scene.show()
        if IS_MAC and not self.scene.mac_done:
            self.scene.mac_done = True
            QTimer.singleShot(0, lambda: setup_macos(self.scene))

    def leave_scene(self, goal: str | None):
        """Сцена скрывается, ящерица появляется у стола и идёт дальше по цели."""
        self.scene.hide()
        self.x = float(self.desk_stand)
        self.y = float(self.ground_y)
        self.goal = goal
        self.show()
        if goal:
            self.route()
        else:
            self.set_state("idle", 400)

    def arrive(self, was_running: bool):
        self.target_x = None
        if self.goal:
            self.route()
        else:
            self.set_state("idle", random.randint(3000, 6000) if was_running else None)

    # ---------- решения ----------

    def flee(self, direction: int):
        target = self.clamp_x(self.x + direction * random.randint(250, 400))
        if abs(target - self.x) < 40:
            direction = -direction
            target = self.clamp_x(self.x + direction * random.randint(250, 400))
        self.walk_to(target, "run")

    def choose_activity(self):
        roll = random.random()
        if roll < 0.35:
            d = random.choice((-1, 1))
            self.walk_to(self.clamp_x(self.x + d * random.randint(120, 500)), "walk")
        elif roll < 0.45:
            d = random.choice((-1, 1))
            self.walk_to(self.clamp_x(self.x + d * random.randint(200, 450)), "run")
        elif roll < 0.6:
            d = random.choice((-1, 1))
            tx = self.clamp_x(self.x + d * random.randint(60, 120))
            self.begin_jump(tx - self.x, d, JUMP_HEIGHT)
        else:
            self.set_state("idle", random.randint(2500, 6000))

    def think(self):
        self.flee_cooldown = max(0.0, self.flee_cooldown - BRAIN_MS)
        if self.drag_offset is not None or self.state in ("fall", "jump", "turn", "type"):
            return

        # Печатаете — ящерица идёт к столу (если спала, сначала просыпается)
        if (self.scene is not None
                and time.monotonic() - self.last_key < TYPE_TRIGGER_S
                and self.goal != "desk"):
            self.goal = "desk"
            if self.state in ("sleep", "curl"):
                self.set_state("wake")
                return

        if self.goal and self.state in ("idle", "blink", "walk", "run"):
            self.route()
            return

        cursor = QCursor.pos()
        cur = (cursor.x(), cursor.y())
        moved = self.last_cursor is not None and cur != self.last_cursor
        self.last_cursor = cur
        dx = cur[0] - (self.x + SIZE / 2)
        dy = cur[1] - (self.y + SIZE / 2)

        if (moved and math.hypot(dx, dy) < FLEE_DIST and self.flee_cooldown == 0
                and self.goal is None
                and self.state in ("idle", "walk", "blink", "run")):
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

    # ---------- шаги состояний ----------

    def tick(self):
        if self.drag_offset is not None:
            return
        self.state_t += LOGIC_MS
        self.advance_animation()

        s = self.state
        if s == "walk":
            self.walk_step(WALK_SPEED)
        elif s == "run":
            self.walk_step(RUN_SPEED)
        elif s == "jump":
            self.jump_step()
        elif s == "fall":
            self.fall_step()
        elif s == "blink" and self.state_t >= BLINK_MS:
            self.set_state("idle")
        elif s == "turn" and self.state_t >= TURN_MS:
            self.facing = -self.facing
            self.set_state(self.next_state)
        elif s == "curl" and self.state_t >= CURL_MS:
            self.set_state("sleep", 10 ** 9)
        elif s == "wake" and self.state_t >= CURL_MS:
            self.set_state("idle", 150)
        elif s == "type" and time.monotonic() - self.last_key > TYPE_IDLE_S:
            self.leave_scene(None)
        elif s == "idle" and self.state_t >= self.state_len:
            if self.goal:
                self.route()
            else:
                self.choose_activity()

        self.place()
        self.refresh()

    def walk_step(self, speed: float):
        if self.target_x is None or self.state_t > WALK_TIMEOUT_MS:
            self.target_x = None
            self.set_state("idle")
            return
        dx = self.target_x - self.x
        if abs(dx) <= speed:
            self.x = float(self.target_x)
            self.arrive(self.state == "run")
            return
        self.x = self.clamp_x(self.x + math.copysign(speed, dx))

    def advance_animation(self):
        s = self.state
        if s == "fall":
            return
        if s == "type":
            if self.scene is not None:
                self.scene.step(LOGIC_MS)
            return
        if s in ("curl", "wake"):
            seq = self.curl_seq if s == "curl" else self.wake_seq
            i = min(len(seq) - 1, int(self.state_t / CURL_MS * len(seq)))
            self.frame_idx = seq[i]
            return
        if s == "sleep":
            self.frame_idx = self.sleep_frame
            return
        group = self.frames[frame_group(s)]
        n = len(group)
        if s in FRAME_MS:
            self.anim_acc += LOGIC_MS
            if self.anim_acc >= FRAME_MS[s]:
                self.anim_acc -= FRAME_MS[s]
                self.frame_idx = (self.frame_idx + 1) % n
        elif s in DURATIONS:
            self.frame_idx = min(n - 1, int(self.state_t / DURATIONS[s] * n))

    # ---------- отрисовка и маска ----------

    def current_pixmap(self) -> QPixmap:
        if self.state == "fall":
            src = self.frames["jump"][-1]
        else:
            group = self.frames[frame_group(self.state)]
            src = group[min(self.frame_idx, len(group) - 1)]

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

    def on_scene_click(self):
        # Клик по столу — ящерица встаёт и идёт на коврик
        if self.state == "type":
            self.leave_scene("rug")

    def mousePressEvent(self, e):
        if e.button() != Qt.LeftButton:
            return
        gp = e.globalPosition().toPoint()
        self.press_pos = gp
        self.drag_offset = gp - self.pos()
        self.dragging = False

    def mouseMoveEvent(self, e):
        if self.drag_offset is None:
            return
        gp = e.globalPosition().toPoint()
        if not self.dragging:
            if (gp - self.press_pos).manhattanLength() < 6:
                return
            self.dragging = True
            self.goal = None
            self.target_x = None
            self.set_state("idle", 999999)
        p = gp - self.drag_offset
        self.x, self.y = float(p.x()), float(p.y())
        self.move(p)

    def mouseReleaseEvent(self, e):
        if self.drag_offset is None:
            return
        self.drag_offset = None
        if not self.dragging:
            self.on_click()
            return
        self.dragging = False
        self.x = self.clamp_x(self.x)
        self.flee_cooldown = max(self.flee_cooldown, FLEE_COOLDOWN_MS)
        if self.y < self.ground_y:
            self.vy = 0.0
            self.set_state("fall")
        else:
            self.y = float(self.ground_y)
            self.set_state("idle")
        self.place()
        self.refresh()

    def on_click(self):
        # Клик по спящей ящерице — она просыпается
        if self.state in ("sleep", "curl"):
            self.goal = None
            self.set_state("wake")
            return
        # Иначе идёт на коврик и ложится
        self.goal = "rug"
        if self.state in ("idle", "blink"):
            self.route()

    def contextMenuEvent(self, e):
        menu = QMenu(self)
        menu.addAction("Выход", QApplication.quit)
        menu.exec(e.globalPos())


def setup_macos(widget: QWidget):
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
    for prop in lizard.props:
        prop.show()
    lizard.show()
    if IS_MAC:
        for w in [*lizard.props, lizard]:
            QTimer.singleShot(0, lambda w=w: setup_macos(w))
    sys.exit(app.exec())


if __name__ == "__main__":
    try:
        main()
    except Exception:
        log_error("[ошибка]\n" + traceback.format_exc())
        raise