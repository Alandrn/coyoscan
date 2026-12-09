"""
Tablero: indicadores del motor en tiempo real al estilo de un cuadro de instrumentos moderno.

Se actualiza solo mientras la página está visible (comparte el hilo de datos en vivo).
"""

import math

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QFont, QPainter, QPen, QRadialGradient
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QSizePolicy, QVBoxLayout, QWidget

from ui import theme
from ui.common import hint_label

PID_RPM, PID_SPEED = 0x0C, 0x0D
PID_COOLANT, PID_FUEL, PID_VOLT, PID_LOAD = 0x05, 0x2F, 0x42, 0x04
PID_THROTTLE, PID_IAT, PID_OIL, PID_MAF = 0x11, 0x0F, 0x5C, 0x10

# Suavizado de la animación (fracción del camino recorrida por cuadro a ~60 fps)
EASE = 0.16


def _font(px, weight=QFont.Normal):
    f = QFont(theme.ui_font_family())
    f.setPixelSize(max(1, int(px)))
    f.setWeight(weight)
    return f


class _Animated:
    """Valor que se acerca suavemente a su objetivo."""

    def __init__(self):
        self.target = None
        self.shown = None

    def set(self, v):
        self.target = v
        if self.shown is None:
            self.shown = v

    def step(self):
        if self.target is None or self.shown is None:
            return False
        d = self.target - self.shown
        if abs(d) < 1e-3:
            return False
        self.shown += d * EASE if abs(d) > 1e-2 else d
        return True


# ====================================================================== medidor circular
class ArcGauge(QWidget):
    """Medidor de 270° con arco degradado, marcas, zona roja y lectura digital al centro."""

    def __init__(self, label, unit, vmin, vmax, major, minor=None, red_from=None, label_div=1, decimals=0):
        super().__init__()
        self.label, self.unit = label, unit
        self.vmin, self.vmax = vmin, vmax
        self.major, self.minor = major, minor
        self.red_from = red_from
        self.label_div = label_div
        self.decimals = decimals
        self.val = _Animated()
        self.available = True
        self.setMinimumSize(260, 260)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)

    def set_value(self, v):
        self.available = True
        self.val.set(max(self.vmin, min(self.vmax * 1.05, float(v))))

    def set_unavailable(self):
        self.available = False
        self.val.target = self.val.shown = None
        self.update()

    def reset(self):
        self.available = True
        self.val.target = self.val.shown = None
        self.update()

    def tick(self):
        if self.val.step():
            self.update()

    def _angle(self, v):
        """Ángulo en grados (0 = 3 en punto, sentido antihorario) para el valor v."""
        frac = (v - self.vmin) / (self.vmax - self.vmin)
        return 225 - 270 * max(0.0, min(1.0, frac))

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        side = min(self.width(), self.height())
        cx, cy = self.width() / 2, self.height() / 2 + side * 0.04
        r = side * 0.42
        w = side * 0.055
        rect = QRectF(cx - r, cy - r, 2 * r, 2 * r)

        # halo de fondo
        halo = QRadialGradient(QPointF(cx, cy), r * 1.15)
        halo.setColorAt(0.0, QColor(255, 90, 54, 26))
        halo.setColorAt(1.0, QColor(255, 90, 54, 0))
        p.setPen(Qt.NoPen)
        p.setBrush(QBrush(halo))
        p.drawEllipse(QPointF(cx, cy), r * 1.15, r * 1.15)

        # pista
        pen = QPen(QColor(theme.RAISED), w, Qt.SolidLine, Qt.RoundCap)
        p.setPen(pen)
        p.drawArc(rect, 225 * 16, -270 * 16)

        # zona roja (arco fino exterior)
        if self.red_from is not None:
            a0 = self._angle(self.red_from)
            ro = r + w * 0.95
            red_rect = QRectF(cx - ro, cy - ro, 2 * ro, 2 * ro)
            p.setPen(QPen(QColor(248, 113, 113, 200), w * 0.28, Qt.SolidLine, Qt.FlatCap))
            p.drawArc(red_rect, int(a0 * 16), int((-45 - a0) * 16))

        # marcas y números
        ticks_r_out = r - w * 0.9
        if self.minor:
            p.setPen(QPen(QColor(theme.FAINT), max(1.0, side * 0.004)))
            v = self.vmin
            while v <= self.vmax + 1e-9:
                a = math.radians(self._angle(v))
                p.drawLine(
                    QPointF(cx + math.cos(a) * ticks_r_out, cy - math.sin(a) * ticks_r_out),
                    QPointF(cx + math.cos(a) * (ticks_r_out - side * 0.02), cy - math.sin(a) * (ticks_r_out - side * 0.02)),
                )
                v += self.minor
        p.setFont(_font(side * 0.045, QFont.DemiBold))
        v = self.vmin
        while v <= self.vmax + 1e-9:
            a = math.radians(self._angle(v))
            hot = self.red_from is not None and v >= self.red_from
            p.setPen(QPen(QColor(theme.DANGER if hot else theme.MUTED), max(1.5, side * 0.008)))
            p.drawLine(
                QPointF(cx + math.cos(a) * ticks_r_out, cy - math.sin(a) * ticks_r_out),
                QPointF(cx + math.cos(a) * (ticks_r_out - side * 0.04), cy - math.sin(a) * (ticks_r_out - side * 0.04)),
            )
            lr = ticks_r_out - side * 0.085
            txt = f"{v / self.label_div:g}"
            p.drawText(QRectF(cx + math.cos(a) * lr - 30, cy - math.sin(a) * lr - 12, 60, 24), Qt.AlignCenter, txt)
            v += self.major

        # arco de valor
        shown = self.val.shown
        if shown is not None and self.available:
            a_end = self._angle(shown)
            span = a_end - 225
            if abs(span) > 0.3:
                grad = QConicalGradient(QPointF(cx, cy), 225)
                grad.setColorAt(0.0, QColor(theme.ACCENT_HI))
                grad.setColorAt(0.75, QColor(theme.ACCENT))
                grad.setColorAt(1.0, QColor(theme.ACCENT))
                hot = self.red_from is not None and shown >= self.red_from
                color_pen = QPen(QBrush(grad) if not hot else QBrush(QColor(theme.DANGER)), w, Qt.SolidLine, Qt.RoundCap)
                p.setPen(color_pen)
                p.drawArc(rect, 225 * 16, int(span * 16))
            # punto brillante en la punta
            a = math.radians(a_end)
            tip = QPointF(cx + math.cos(a) * r, cy - math.sin(a) * r)
            glow = QRadialGradient(tip, w * 1.4)
            glow.setColorAt(0.0, QColor(255, 255, 255, 230))
            glow.setColorAt(0.35, QColor(255, 140, 100, 160))
            glow.setColorAt(1.0, QColor(255, 90, 54, 0))
            p.setPen(Qt.NoPen)
            p.setBrush(QBrush(glow))
            p.drawEllipse(tip, w * 1.4, w * 1.4)

        # textos centrales
        # etiqueta en el hueco inferior del arco
        p.setPen(QColor(theme.MUTED))
        p.setFont(_font(side * 0.05, QFont.DemiBold))
        p.drawText(QRectF(cx - r, cy + r * 0.68, 2 * r, side * 0.08), Qt.AlignCenter, self.label.upper())
        if not self.available:
            value_txt, color = "N/D", theme.FAINT
        elif shown is None:
            value_txt, color = "—", theme.FAINT
        else:
            disp = self.val.target if abs(self.val.target - shown) < (self.vmax - self.vmin) * 0.002 else shown
            value_txt = f"{disp:.{self.decimals}f}"
            hot = self.red_from is not None and shown >= self.red_from
            color = theme.DANGER if hot else theme.TEXT
        p.setPen(QColor(color))
        p.setFont(_font(side * 0.2, QFont.Bold))
        p.drawText(QRectF(cx - r, cy - side * 0.13, 2 * r, side * 0.24), Qt.AlignCenter, value_txt)
        p.setPen(QColor(theme.MUTED))
        p.setFont(_font(side * 0.055, QFont.DemiBold))
        p.drawText(QRectF(cx - r, cy + side * 0.11, 2 * r, side * 0.08), Qt.AlignCenter, self.unit)
        p.end()


# ====================================================================== barra con zonas
class ZoneBar(QWidget):
    """Barra horizontal fina con zonas de color y marcador del valor actual."""

    def __init__(self, vmin, vmax, zones):
        super().__init__()
        self.vmin, self.vmax = vmin, vmax
        self.zones = zones  # [(desde, hasta, color)]
        self.val = _Animated()
        self.setFixedHeight(14)

    def tick(self):
        if self.val.step():
            self.update()

    def paintEvent(self, _):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        h = 6
        y = (self.height() - h) / 2
        w = self.width()
        p.setPen(Qt.NoPen)
        p.setBrush(QColor(theme.RAISED))
        p.drawRoundedRect(QRectF(0, y, w, h), 3, 3)
        span = self.vmax - self.vmin
        for a, b, col in self.zones:
            x0 = (max(a, self.vmin) - self.vmin) / span * w
            x1 = (min(b, self.vmax) - self.vmin) / span * w
            c = QColor(col)
            c.setAlpha(70)
            p.setBrush(c)
            p.drawRoundedRect(QRectF(x0, y, max(0, x1 - x0), h), 3, 3)
        v = self.val.shown
        if v is not None:
            frac = max(0.0, min(1.0, (v - self.vmin) / span))
            col = QColor(theme.TEXT)
            for a, b, c in self.zones:
                if a <= v <= b:
                    col = QColor(c)
            p.setBrush(col)
            p.drawRoundedRect(QRectF(0, y, frac * w, h), 3, 3)
            p.setBrush(QColor("white"))
            p.drawEllipse(QPointF(max(5, min(w - 5, frac * w)), self.height() / 2), 5, 5)
        p.end()


# ====================================================================== tarjeta pequeña
class MetricTile(QFrame):
    def __init__(self, label, unit, icon, vmin, vmax, zones, decimals=0, warn=None):
        """
        zones: [(desde, hasta, color)] para la barra y el color del valor.
        warn: función valor -> texto de alerta (o None).
        """
        super().__init__()
        self.setObjectName("card")
        self.unit = unit
        self.decimals = decimals
        self.warn = warn
        self.zones = zones
        self.setMinimumHeight(118)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(16, 12, 16, 12)
        lay.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(8)
        ic = QLabel(theme.ICONS.get(icon, ""))
        ic.setFont(theme.icon_font(11))
        ic.setStyleSheet(f"color: {theme.MUTED};")
        top.addWidget(ic)
        lbl = QLabel(label.upper())
        lbl.setObjectName("statLabel")
        top.addWidget(lbl)
        top.addStretch(1)
        self.lbl_warn = QLabel("")
        self.lbl_warn.setStyleSheet(f"color: {theme.DANGER}; font-size: 8.5pt; font-weight: 700;")
        top.addWidget(self.lbl_warn)
        lay.addLayout(top)
        row = QHBoxLayout()
        row.setSpacing(6)
        self.lbl_value = QLabel("—")
        self.lbl_value.setStyleSheet("font-size: 22pt; font-weight: 700;")
        row.addWidget(self.lbl_value, 0, Qt.AlignBottom)
        self.lbl_unit = QLabel(unit)
        self.lbl_unit.setStyleSheet(f"color: {theme.MUTED}; font-size: 11pt; font-weight: 600; padding-bottom: 5px;")
        row.addWidget(self.lbl_unit, 0, Qt.AlignBottom)
        row.addStretch(1)
        lay.addLayout(row)
        self.bar = ZoneBar(vmin, vmax, zones)
        lay.addWidget(self.bar)

    def _color(self, v):
        for a, b, c in self.zones:
            if a <= v <= b:
                return c
        return theme.TEXT

    def set_value(self, v):
        self.bar.val.set(float(v))
        self.lbl_value.setText(f"{v:.{self.decimals}f}")
        self.lbl_value.setStyleSheet(f"font-size: 22pt; font-weight: 700; color: {self._color(v)};")
        self.lbl_unit.setText(self.unit)
        msg = self.warn(v) if self.warn else ""
        text, color = msg if isinstance(msg, tuple) else (msg, theme.DANGER)
        self.lbl_warn.setText(text)
        self.lbl_warn.setStyleSheet(f"color: {color}; font-size: 8.5pt; font-weight: 700;")

    def set_unavailable(self):
        self.lbl_value.setText("N/D")
        self.lbl_value.setStyleSheet(f"font-size: 22pt; font-weight: 700; color: {theme.FAINT};")
        self.lbl_unit.setText("")
        self.lbl_warn.setText("")
        self.bar.val.target = self.bar.val.shown = None
        self.bar.update()

    def reset(self):
        self.lbl_value.setText("—")
        self.lbl_value.setStyleSheet(f"font-size: 22pt; font-weight: 700; color: {theme.FAINT};")
        self.lbl_unit.setText(self.unit)
        self.lbl_warn.setText("")
        self.bar.val.target = self.bar.val.shown = None
        self.bar.update()

    def tick(self):
        self.bar.tick()


# ====================================================================== pestaña
class DashboardTab(QWidget):
    def __init__(self, app):
        super().__init__()
        self.app = app
        self.active = False
        self.supported = set()
        lay = QVBoxLayout(self)

        top = QHBoxLayout()
        self.lbl_hint = hint_label("Conecta el adaptador: el tablero se actualiza solo mientras esta página está abierta.")
        top.addWidget(self.lbl_hint, 1)
        self.lbl_rate = QLabel("En pausa")
        self.lbl_rate.setObjectName("chip")
        top.addWidget(self.lbl_rate)
        lay.addLayout(top)

        # ---- medidores principales
        gauges = QHBoxLayout()
        gauges.setSpacing(12)
        self.g_rpm = ArcGauge("RPM", "rpm", 0, 8000, 1000, 250, red_from=6500, label_div=1000)
        self.g_speed = ArcGauge("Velocidad", "km/h", 0, 240, 40, 10)
        for g in (self.g_rpm, self.g_speed):
            card = QFrame()
            card.setObjectName("card")
            cl = QVBoxLayout(card)
            cl.setContentsMargins(8, 8, 8, 8)
            cl.addWidget(g)
            gauges.addWidget(card, 1)
        lay.addLayout(gauges, 3)

        # ---- indicadores secundarios
        blue, green, amber, red = theme.INFO, theme.SUCCESS, theme.WARNING, theme.DANGER
        self.tiles = {
            PID_COOLANT: MetricTile(
                "Temp. motor", "°C", "bolt", 40, 130, [(-40, 70, blue), (70, 105, green), (105, 112, amber), (112, 200, red)],
                warn=lambda v: "SOBRECALENTAMIENTO" if v >= 112 else (("Calentando", theme.INFO) if v < 60 else ""),
            ),
            PID_FUEL: MetricTile(
                "Combustible", "%", "gauge", 0, 100, [(0, 12, red), (12, 25, amber), (25, 101, green)],
                warn=lambda v: "RESERVA" if v < 12 else "",
            ),
            PID_VOLT: MetricTile(
                "Batería / carga", "V", "bolt", 10, 16, [(0, 11.8, red), (11.8, 12.4, amber), (12.4, 14.9, green), (14.9, 20, red)],
                decimals=1, warn=lambda v: "BAJO" if v < 11.8 else ("ALTO" if v > 14.9 else ""),
            ),
            PID_LOAD: MetricTile("Carga del motor", "%", "chip", 0, 100, [(0, 70, green), (70, 90, amber), (90, 101, red)]),
            PID_THROTTLE: MetricTile("Acelerador", "%", "gauge", 0, 100, [(0, 101, theme.ACCENT)]),
            PID_OIL: MetricTile(
                "Temp. aceite", "°C", "bolt", 40, 150, [(-40, 70, blue), (70, 120, green), (120, 135, amber), (135, 200, red)],
                warn=lambda v: "ALTA" if v >= 135 else "",
            ),
            PID_IAT: MetricTile("Aire de admisión", "°C", "gauge", -20, 80, [(-40, 50, green), (50, 65, amber), (65, 200, red)]),
            PID_MAF: MetricTile("Flujo de aire (MAF)", "g/s", "pulse", 0, 150, [(0, 1000, theme.INFO)], decimals=1),
        }
        grid = QGridLayout()
        grid.setSpacing(12)
        for i, t in enumerate(self.tiles.values()):
            grid.addWidget(t, i // 4, i % 4)
        lay.addLayout(grid, 2)

        self.anim = QTimer(self)
        self.anim.setInterval(16)
        self.anim.timeout.connect(self._tick)
        app.worker.live_data.connect(self.on_data)

    # ------------------------------------------------------------------ ciclo de vida
    def pids(self):
        wanted = [PID_RPM, PID_SPEED, PID_COOLANT, PID_FUEL, PID_VOLT, PID_LOAD, PID_THROTTLE, PID_OIL, PID_IAT, PID_MAF]
        return [p for p in wanted if p in self.supported]

    def showEvent(self, e):
        super().showEvent(e)
        self.start()

    def hideEvent(self, e):
        super().hideEvent(e)
        self.stop()

    def start(self):
        if not self.isVisible():
            return
        sc = self.app.scanner
        connected = bool(self.app.elm and self.app.elm.transport.is_open and self.app.elm.connected)
        if not connected or sc is None:
            self.lbl_hint.setText("Conecta el adaptador: el tablero se actualiza solo mientras esta página está abierta.")
            self._reset_all()
            return
        self.supported = set(sc.all_supported)
        for g, pid in ((self.g_rpm, PID_RPM), (self.g_speed, PID_SPEED)):
            if pid not in self.supported:
                g.set_unavailable()
        for pid, t in self.tiles.items():
            if pid not in self.supported:
                t.set_unavailable()
        self.active = True
        self.anim.start()
        self.lbl_hint.setText("Lectura en tiempo real. Pocos indicadores = actualización más rápida. 'N/D' = el auto no reporta ese dato.")
        self.app.update_live()

    def stop(self):
        if self.active:
            self.active = False
            self.anim.stop()
            self.lbl_rate.setText("En pausa")
            self.app.update_live()

    def _reset_all(self):
        self.g_rpm.reset()
        self.g_speed.reset()
        for t in self.tiles.values():
            t.reset()
        self.lbl_rate.setText("En pausa")

    # ------------------------------------------------------------------ datos
    def on_data(self, values, rate):
        if not self.active:
            return
        self.lbl_rate.setText(f"●  En vivo · {rate:.1f} lecturas/s")
        for pid, (value, _text, _ecu) in values.items():
            if not isinstance(value, (int, float)):
                continue
            if pid == PID_RPM:
                self.g_rpm.set_value(value)
            elif pid == PID_SPEED:
                self.g_speed.set_value(value)
            elif pid in self.tiles:
                self.tiles[pid].set_value(value)

    def _tick(self):
        self.g_rpm.tick()
        self.g_speed.tick()
        for t in self.tiles.values():
            t.tick()
