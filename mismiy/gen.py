import logging
import re
import shutil
from collections.abc import Mapping, Sequence
from datetime import datetime
from functools import partial
from importlib.metadata import version
from pathlib import Path
from typing import Any
from urllib.parse import urljoin

from babel import Locale
from chevron import render

from .links import Link, munged
from .loader import Figure, Loader, Page, datetime_naïve
from .mustache_utils import as_duration_lambda, locale_date_lambda, locale_plural_lambda
from .tagging import Tagging
from .xml import Doc, Elt

logger = logging.getLogger(__name__)


class Gen:
    page_size = 12

    tpl_dir: Path
    static_dir: Path | None
    omit_dot_html: bool
    locale: Locale

    def __init__(
        self,
        tpl_dir: Path | str,
        static_dir: Path | str | None = None,
        omit_dot_html: bool = False,
        locale: str | Locale | None = None,
    ):
        self.tpl_dir = Path(tpl_dir)
        self.flush_tpls()
        if static_dir:
            self.static_dir = Path(static_dir)
        else:
            static_dir = self.tpl_dir.parent / "static"
            if static_dir.is_dir():
                self.static_dir = static_dir
            else:
                self.static_dir = None
        self.omit_dot_html = omit_dot_html
        self.locale = (
            locale
            if isinstance(locale, Locale)
            else Locale.parse(locale) if locale else Locale.default()
        )

    def flush_tpls(self):
        """Discard cached templates and reload."""
        self.templates = {
            self.fname(file): file.read_text()
            for file in self.tpl_dir.glob("**/*")
            if file.is_file()
        }

    def render_pages(self, loader: Loader, public_path: Path | str):
        """Generate HTML files in the specified directory."""
        public_path = Path(public_path)
        if self.static_dir:
            shutil.copytree(self.static_dir, public_path, dirs_exist_ok=True)
        elif not public_path.exists():
            public_path.mkdir()

        # Make an index of the pages by tags.
        tagging = Tagging()
        index_page = None
        for page in loader.pages():
            if page.name == "index":
                index_page = page
                continue
            tagging.add(page)

        # Now we can render the individual pages.
        for page in loader.pages():
            if page.name == "index":
                continue

            layout = page.meta["kind"]
            context = page.context(
                self.locale, tagging, omit_dot_html=self.omit_dot_html
            )
            self._render_1(public_path, f"{page.name}.html", context, f"{layout}.html")

        # Now let’s render the index pages.
        self.render_index(loader, tagging, public_path, index_page)
        self.render_tagged(tagging, public_path)

        post_count = len(loader.posts())
        page_count = (post_count + self.page_size - 1) // self.page_size
        for i in range(page_count):
            feed_path = public_path / (self.feed_href(page=i + 1))
            with feed_path.open("w", encoding="UTF-8") as f:
                self._atom_feed(loader, page=(i + 1)).write_to(f)

    def render_index(
        self,
        loader: Loader,
        tagging: Tagging,
        public_path: Path,
        index_page: Page | None,
    ):
        tag_infos = tagging.narrowing_tags([])  # This can’t possibly work, can it?
        context = {
            "reverse_chronological": [
                p.reference(self.locale, tagging, omit_dot_html=self.omit_dot_html)
                for p in reversed(loader.posts())
            ],
            "tags": sorted(
                (
                    munged(tag_info, omit_dot_html=self.omit_dot_html)
                    for tag_info in tag_infos
                ),
                key=lambda t: (-t.count, t.label),
            ),
            "is_index": True,
        }
        if index_page:
            context.update(index_page.context(self.locale, tagging))
        context.setdefault("links", []).append(
            Link("alternate", self.feed_href(page=1), type="application/atom+xml")
        )
        self._render_1(public_path, "index.html", context)

    def render_tagged(self, tagging: Tagging, public_path: Path):
        first = True
        for tags, pages in tagging.pages_by_tags.items():
            context = {
                "tags": sorted(
                    (
                        munged(tagging.tag_info(tag), omit_dot_html=self.omit_dot_html)
                        for tag in tags
                    ),
                    key=lambda t: (-t.count, t.label),
                ),
                "narrowings": [
                    munged(info, omit_dot_html=self.omit_dot_html)
                    for info in tagging.narrowing_tags(tags)
                ],
                "widenings": [
                    munged(info, omit_dot_html=self.omit_dot_html)
                    for info in tagging.widening_tags(tags)
                ],
                "reverse_chronological": [
                    p.reference(self.locale, tagging, omit_dot_html=self.omit_dot_html)
                    for p in reversed(pages)
                ],
                "dotdotslash": "../",
            }
            name = tagging.tags_file(tags)
            if first:
                subdir = public_path / name.rpartition("/")[0]
                if not subdir.exists():
                    subdir.mkdir(parents=True)
            self._render_1(public_path, name, context, tpl_name="tagged.html")

    def _render_1(
        self,
        public_path: Path,
        name: str,
        context: dict[str, Any],
        tpl_name: str | None = None,
    ):
        more_context = {
            "plural": locale_plural_lambda(self.locale),
            "as_date": locale_date_lambda(self.locale),
            "as_duration": as_duration_lambda,
        }
        # Add has_foo for all lists to facilitate existence checks.
        for k, v in context.items():
            if isinstance(v, Sequence) and not isinstance(v, (str, bytes)):
                more_context[f"has_{k}"] = bool(v)

                if v:
                    x = v[0]
                    try:
                        # We want to set a flag to mark the first item.
                        if isinstance(x, Mapping):
                            x["first"] = True
                        elif isinstance(x, object):
                            x.first = True
                    except TypeError:
                        logger.error(
                            "Failed to masrk first element of %r", exc_info=True
                        )

        if figures := context.get("figures"):
            body_html = self._render_figures(
                figures, "figure.html", context["body_html"]
            )
            more_context["body_html"] = body_html

        out_file = public_path / name
        html = render(
            self.templates[tpl_name or name],
            context | more_context,
            partials_dict=self.templates,
        )
        out_file.write_text(html, encoding="UTF-8")

    def _render_figures(
        self, figures: list[Figure], template_name: str, body_html: str
    ) -> str:
        # Replace figures with rendered template.
        # First, make a regexp that matches image tags that reference figures.
        ids = "|".join(f.id for f in figures)
        figure_re = re.compile(
            rf'<p><img src="(?P<src>{ids})" alt="(?P<alt>[^"]*)" /></p>\n'
        )
        # Now replace them with rendering of the figure template.
        body_html = figure_re.sub(
            partial(self._render_figure, figures, template_name), body_html
        )
        return body_html

    def _render_figure(
        self, figures: list[Figure], template_name: str, m: re.Match[str]
    ) -> str:
        """Function giving the substitution for a regex match against a figure."""
        figure_id = m["src"]
        figure = next(f for f in figures if f.id == figure_id)

        if alt_text := m["alt"]:
            figure.alt = alt_text
        return render(
            self.templates[template_name], figure, partials_dict=self.templates
        )

    def _atom_feed(self, loader: Loader, page: int) -> Doc:
        doc = Doc("atom:feed")
        posts = loader.posts()
        page_count = (len(posts) + self.page_size - 1) // self.page_size
        if page > 1:
            offset = (page - 1) * self.page_size
            posts = posts[-offset - self.page_size : -offset]
        else:
            posts = posts[-self.page_size :]
        posts.reverse()

        # Feed metadata comes first
        doc.element("atom:id", {}, loader.id)
        doc.element("atom:title", {}, loader.title)
        if src := loader.icon:
            doc.element("atom:icon", {}, src)
        if src := loader.logo:
            doc.element("atom:logo", {}, src)
        if url := loader.url:
            self_href = urljoin(url, self.feed_href(page))
            doc.attrs["xml:base"] = self_href
            doc.element(
                "atom:link",
                {"rel": "self", "href": self_href},
            )
            if page == 1:
                doc.element("atom:link", {"rel": "alternate", "href": url})

        if page > 1:
            doc.element(
                "atom:link",
                {"rel": "first", "href": self.feed_href(1)},
            )
            doc.element(
                "atom:link",
                {"rel": "previous", "href": self.feed_href(page - 1)},
            )
        if page < page_count:
            doc.element(
                "atom:link",
                {"rel": "next", "href": self.feed_href(page + 1)},
            )
            doc.element(
                "atom:link",
                {"rel": "last", "href": self.feed_href(page_count)},
            )

        updated = max(
            (p.meta.get("updated", p.meta["published"]) for p in posts),
            default=datetime(2024, 5, 5),
        )
        doc.element("atom:updated", {}, atom_date(updated))
        doc.element(
            "atom:generator",
            {"uri": "https://github.com/pdc/mismiy", "version": version("mismiy")},
            "Mismiy",
        )

        # Entries go at end.
        for post in posts:
            doc.append(self._atom_entry(loader, post))
        return doc

    def _atom_entry(self, loader: Loader, post: Page) -> Elt:
        result = Elt("atom:entry")
        result.element("atom:id", post.make_id(loader.id))
        result.element("atom:title", post.meta["title"])
        if summary := post.meta.get("summary"):
            result.element("atom:summary", {}, summary)
        result.element("atom:published", atom_date(post.meta["published"]))
        updated = post.meta.get("updated") or post.meta["published"]
        result.element("atom:updated", atom_date(updated))
        if person := post.meta.get("author"):
            result.append(person.atom_person("atom:author"))
        result.element(
            "atom:link", {"rel": "alternate", "type": "text/html", "href": post.href}
        )
        body_html = post.body_html()
        if figures := post.resolve_figures():
            body_html = self._render_figures(figures, "atom_figure.html", body_html)
        result.element("atom:content", {"type": "html"}, body_html)
        return result

    def feed_href(self, page):
        return f"feed-{page}.atom" if page > 1 else "feed.atom"

    def fname(self, file: Path) -> str:
        return str(file.relative_to(self.tpl_dir))


def atom_date(d: datetime) -> str:
    # Atom does not allow timestamps without time zones.
    assert not datetime_naïve(d)
    return d.isoformat()
