"""Windows offscreen Qt does not populate its system font database."""
from PySide6.QtGui import QFontDatabase,QFont
from PySide6.QtWidgets import QApplication
from pathlib import Path
import os


def init_fonts():
    if not QFontDatabase.families():
        fonts = Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts"
        for name in ("segoeui","segoeuib","seguisb","georgia","georgiab"):
            QFontDatabase.addApplicationFont(str(fonts/(name+".ttf")))
        QApplication.setFont(QFont("Segoe UI",9))


def memory():
    import ctypes
    counters = (ctypes.c_size_t*9)()
    ctypes.windll.psapi.GetProcessMemoryInfo(ctypes.c_void_p(-1),
                                             ctypes.byref(counters),ctypes.sizeof(counters))
    return round(counters[2]/1024**2,1)
