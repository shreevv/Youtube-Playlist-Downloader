"""Compact mixins backing ``MainWindow``."""

from app.ui.shell.analysis import AnalysisMixin
from app.ui.shell.pages import PagesBuilderMixin
from app.ui.shell.queue_presentation import QueuePresentationMixin

__all__ = ["AnalysisMixin", "PagesBuilderMixin", "QueuePresentationMixin"]
