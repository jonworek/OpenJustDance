"""Desktop UI, with a lazy entry point so geometry helpers need no Qt."""

__all__ = ["MainWindow"]


def __getattr__(name):
    if name == "MainWindow":
        from apps.desktop.ui.views import MainWindow

        return MainWindow
    raise AttributeError(name)
