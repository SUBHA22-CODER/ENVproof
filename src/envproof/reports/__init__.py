"""Render a report. Everything that came from a repository is untrusted text."""

from envproof.reports.html import to_html
from envproof.reports.markdown import to_markdown
from envproof.reports.terminal import to_terminal

__all__ = ["to_html", "to_markdown", "to_terminal"]
