"""
Pantalla de inicio (splash) de CoyoScan: logo + nombre mientras se construye la ventana principal.
Si falta el logo se muestra solo el nombre.
"""

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QFont, QPainter, QPixmap
from PySide6.QtWidgets import QSplashScreen

from ui import theme

W, H = 420, 300


def make_splash() -> QSplashScreen:
    canvas = QPixmap(W, H)
    canvas.fill(QColor(theme.BG))
    p = QPainter(canvas)
    p.setRenderHint(QPainter.Antialiasing)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    p.setPen(QColor(theme.BORDER_HI))
    p.drawRect(0, 0, W - 1, H - 1)

    logo = QPixmap(theme.resource_path("assets", "coyoscan.png"))
    top = 40
    if not logo.isNull():
        logo = logo.scaled(140, 140, Qt.KeepAspectRatio, Qt.SmoothTransformation)
        p.drawPixmap((W - logo.width()) // 2, top, logo)
        top += logo.height() + 14
    else:
        top += 70

    f = QFont(theme.ui_font_family(), 22)
    f.setBold(True)
    p.setFont(f)
    p.setPen(QColor(theme.TEXT))
    p.drawText(QRect(0, top, W, 36), Qt.AlignHCenter, "CoyoScan")
    f2 = QFont(theme.ui_font_family(), 10)
    p.setFont(f2)
    p.setPen(QColor(theme.MUTED))
    p.drawText(QRect(0, top + 38, W, 22), Qt.AlignHCenter, "Diagnóstico OBD-II")
    p.end()

    splash = QSplashScreen(canvas, Qt.WindowStaysOnTopHint)
    return splash


def show_message(splash: QSplashScreen, text: str):
    splash.showMessage(text, Qt.AlignBottom | Qt.AlignHCenter, QColor(theme.ACCENT_HI))
