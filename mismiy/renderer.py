"""Customized HTML renderer for mistletoe."""

from dataclasses import dataclass
from typing import Self

from mistletoe.html_renderer import HtmlRenderer
from mistletoe.span_token import Link

from mismiy.links import munged


@dataclass
class ALink:
    href: str
    label: str
    title: str | None

    @classmethod
    def from_token(cls, token: Link) -> Self:
        return cls(token.target, token.label, token.title)


class MismiyRenderer(HtmlRenderer):
    # For now the only munging we do is stripping the `.html` suffix.
    # If we want to get more complicated we can replace this field with a function.
    omit_dot_html: bool

    def __init__(self, omit_dot_html=False):
        self.omit_dot_html = omit_dot_html
        super().__init__()

    def render_link(self, token: Link):
        # Doesn’t seem to be a clean way to create a modified link, so we will munge in-place.
        new_link = munged(ALink.from_token(token), omit_dot_html=self.omit_dot_html)
        token.target = new_link.href
        return super().render_link(token)
