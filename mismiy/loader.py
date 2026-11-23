import json
import logging
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import date, datetime, timezone, tzinfo
from pathlib import Path
from typing import Any, Self
from uuid import UUID, uuid5
from zoneinfo import ZoneInfo

from babel import Locale
from mistletoe.block_token import Document
from strictyaml import Any as Any_Yaml
from strictyaml import (
    Datetime,
    Email,
    Enum,
    Int,
    Map,
    MapPattern,
    Optional,
    Seq,
    Str,
    UniqueSeq,
    Url,
    as_document,
)
from strictyaml import load as yaml_load

from mismiy.renderer import MismiyRenderer

from .links import Link, munged, url_relative_to
from .mustache_utils import ExpandedDate
from .tagging import Tagging
from .xml import Elt

logger = logging.getLogger(__name__)

NAMESPACE_BLOG = UUID("30c72114-7908-4a69-84ff-7ed69090220d")

blank_line = re.compile(r"\s*\n\s*\n")
date_re = re.compile(r"^(20\d{2})-(\d{2})-(\d{2})")

person_schema = Str() | Map(
    {
        "name": Str(),
        Optional("uri"): Url(),
        Optional("email"): Email(),
    }
)

figure_schema = Map(
    {
        Optional("id"): Str() | Int(),
        "src": Str() | MapPattern(Str(), Str()),
        Optional("width"): Int(),
        Optional("height"): Int(),
        Optional("caption"): Str(),
        Optional("description"): Str(),
    }
)
page_schema = Map(
    {
        "title": Str(),
        Optional("summary"): Str(),
        Optional("author"): person_schema,
        Optional("id"): Str(),
        Optional("published"): Datetime(),
        Optional("updated"): Datetime(),
        Optional("tags"): UniqueSeq(Str()),
        Optional("ordinal"): Int(),
        Optional("figures"): Seq(figure_schema),
        Optional("data"): Any_Yaml(),
    }
)
meta_schema = Map(
    {
        Optional("title"): Str(),
        Optional("id"): Str(),
        Optional("url"): Url(),
        Optional("icon"): Url(),  # Rarely used Atom field
        Optional("logo"): Url(),  # Even more rarely used Atom element
        Optional("tz"): Str(),
        Optional("kind"): Enum(["post", "page"]),
    }
)
# In the above, the `id` fields are `Str` rather than `Url` because
# the URL validator does not like URLs that start with `tag:` and `urn:`.


@dataclass
class Person:
    name: str
    uri: str | None = None
    email: str | None = None

    def atom_person(self, etype: str = "atom:author") -> Elt:
        result = Elt(etype)
        result.element("atom:name", self.name)
        if self.uri:
            result.element("atom:uri", self.uri)
        if self.email:
            result.element("atom:email", self.email)
        return result

    @classmethod
    def new(cls, obj: str | Mapping[str, str]) -> Self:
        if isinstance(obj, str):
            return cls(obj)
        return cls(**obj)


@dataclass
class Figure:
    """One figure on a page (generally an image with optional caption)."""

    id: str
    src_by_res: dict[str, str]
    caption: str | None = None
    description: str | None = None
    width: int | None = None
    height: int | None = None
    alt: str | None = None
    _srcset: str | None = None
    omit_dot_html: bool | None = None

    @property
    def src(self):
        return self.src_by_res["1x"]

    @property
    def srcset(self):
        """Value suitable for a srcset attrbiute."""
        if not self._srcset and self.src_by_res:
            result = ", ".join(
                f"{src} {res}"
                for res, src in sorted(self.src_by_res.items(), reverse=True)
                if res != "1x"
            )
            if result:
                self._srcset = result
        return self._srcset

    @property
    def caption_html(self):
        """The caption of the figure, formatted as HTML fragment.

        The outermost <p>…</p> is stripped off.
        """
        if self.caption:
            return self._render(self.caption)

    @property
    def description_html(self):
        """The description of the figure, formatted as HTML fragment.

        The outermost <p>…</p> is stripped off.
        """
        if self.description:
            return self._render(self.description)

    @classmethod
    def from_spec(cls, spec: dict):
        """Given a spec matching the figure_schema, rethrn a Figure instance."""
        if spec:
            match spec.get("src"):
                case None:
                    src_by_res = None
                case str(src):
                    src_by_res = {"1x": src}
                case specs:
                    src_by_res = specs
            return cls(
                spec.get("id"),
                src_by_res,
                spec.get("caption"),
                spec.get("description"),
                _srcset=spec.get("srcset"),
                width=spec.get("width"),
                height=spec.get("height"),
            )

    def _render(self, text: str) -> str:
        with MismiyRenderer(self.omit_dot_html) as renderer:
            return without_p(renderer.render(Document(text)))


def without_p(html: str) -> str:
    return html.rstrip().removeprefix("<p>").removesuffix("</p>")


@dataclass
class Page:
    """One page on the site."""

    name: str  # Identifies the page. May include slashes if the source directory has subdirectories
    meta: Mapping[str, Any]
    body: str
    links: list[Link] = field(default_factory=list)

    @property
    def href(self):
        return f"{self.name}.html"

    @property
    def dotdotslash(self):
        return "".join(["../"] * (len(self.name.split("/")) - 1))

    def context(self, locale: Locale, tagging: Tagging, *, omit_dot_html=False) -> dict:
        result = self.reference(locale, tagging, omit_dot_html=omit_dot_html)
        result["dotdotslash"] = self.dotdotslash
        result["body_html"] = self.body_html(omit_dot_html=omit_dot_html)

        links_by_rel = {}
        links = []
        for link in self.links:
            munged_link = munged(link, omit_dot_html=omit_dot_html)
            links_by_rel.setdefault(link.rel, []).append(munged_link)
            links.append(munged_link)
        result["links"] = links
        result["links_by_rel"] = links_by_rel

        if figures := self.resolve_figures():
            for figure in figures:
                figure.omit_dot_html = omit_dot_html
            result["figures"] = figures
            result["figures_by_id"] = {f.id: f for f in figures}
        if data := self.meta.get("data"):
            result["data_json"] = json.dumps(data, indent=4)

        return result

    def resolve_figures(self):
        """Return Figure instances.

        The figures will all have ids, even if none was originally supplied.
        """
        if figure_specs := self.meta.get("figures"):
            figures = [Figure.from_spec(spec) for spec in figure_specs]
            needs_id = [f for f in figures if not f.id]
            for i, f in enumerate(needs_id):
                f.id = f"fig{i + 1}"
            return figures

    def reference(
        self, locale: Locale, tagging: Tagging, *, omit_dot_html=False
    ) -> dict:
        """Just enough context for the link to this page."""
        result = {
            k: ExpandedDate(locale, d) if isinstance(d, (datetime, date)) else d
            for k, d in self.meta.items()
        }
        result["name"] = self.name
        result["href"] = self.href.removesuffix(".html") if omit_dot_html else self.href
        if tagging and (tags_infos := tagging.page_tags(self)):
            result["tags"] = [
                munged(info, omit_dot_html=omit_dot_html) for info in tags_infos
            ]
        return result

    def body_html(self, omit_dot_html=False) -> str:
        """The body of the entry, formatted as HTML fragment."""
        with MismiyRenderer(omit_dot_html=omit_dot_html) as renderer:
            return renderer.render(Document(self.body))

    def make_id(self, feed_id: str):
        """Given id of feed, create a unique id for this post."""
        if result := self.meta.get("id"):
            return result
        if feed_id.startswith("tag:") and "/" not in feed_id:
            colon = "" if feed_id.endswith(":") else ":"
            return f"{feed_id}{colon}{self.name}"
        if feed_id.startswith("urn:uuid"):
            namespace_uuid = feed_id.removeprefix("urn:uuid:")
            uuid = uuid5(UUID(namespace_uuid), self.name)
            return f"urn:uuid:{uuid}"
        slash = "" if feed_id.endswith("/") else "/"
        return f"{feed_id}{slash}{self.name}"

    @classmethod
    def from_text(cls, name: str, text: str, tz: tzinfo) -> "Page":
        """Create a post from this document.

        Arguments:
            name: names the post; usually filename without extension
            text: content of the post, with metadata separated from
                body by a bank line
            tz: the tzinfo value to use for published dates lacking
                a time zone
        """
        if text.startswith("---\n"):
            # New style, with front matter wrapped in `---`.
            parts = text.split("\n---\n", 1)
        else:
            # Old style, with front matter followed by a blank line.
            parts = blank_line.split(text, 1)
        if len(parts) != 2:
            raise ValueError(
                "Could not split text in to front matter and body. "
                "Expected either --- markers or blank line as separator."
            )
        meta = yaml_load(parts[0], page_schema).data
        if not meta.get("published") and (m := date_re.search(name)):
            meta["published"] = datetime(int(m[1]), int(m[2]), int(m[3]))
        for k, v in meta.items():
            if isinstance(v, datetime) and datetime_naïve(v):
                meta[k] = v.replace(tzinfo=tz)
        if obj := meta.get("author"):
            meta["author"] = Person.new(obj)
        return cls(name, meta, body=parts[1])

    @classmethod
    def from_file(cls, name: str, file: Path, tz: tzinfo) -> "Page":
        return cls.from_text(name, file.read_text(encoding="UTF-8"), tz)


class Source:
    """Loads pages from a directory full of Markdown files."""

    meta_file_name = "META.yaml"

    def __init__(
        self, pages_dir: Path | str, include_drafts=False, now: datetime | None = None
    ):
        self._meta = None
        self._pages = None
        self.pages_dir = Path(pages_dir)
        self.include_drafts = include_drafts
        self.now = now.astimezone(self.tz) if now else datetime.now(self.tz)

    @property
    def kind(self):
        """Return one of `page` or `post`."""
        return self.meta["kind"]

    @property
    def id(self):
        return self.meta["id"]

    @property
    def title(self):
        return self.meta["title"]

    @property
    def tz(self):
        return self.meta["tz"]

    @property
    def url(self):
        return self.meta.get("url")

    @property
    def icon(self):
        return self.meta.get("icon")

    @property
    def logo(self):
        return self.meta.get("logo")

    @property
    def meta(self):
        """Metadata about the blog as a whole."""
        if self._meta is None:
            meta_file = self.pages_dir / self.meta_file_name
            if meta_file.exists():
                self._meta = yaml_load(meta_file.read_text(), meta_schema).data
                logger.info("Loaded metadata from %s", meta_file)
            else:
                self._meta = {}
            # Ensure we have the minimum metadata.
            if not self._meta.get("id"):
                uuid = uuid5(NAMESPACE_BLOG, str(self.pages_dir.absolute()))
                self._meta["id"] = f"urn:uuid:{uuid}"
            if not self.meta.get("title"):
                p = self.pages_dir.absolute()
                while p.name == "posts":
                    p = p.parent
                self._meta["title"] = p.name
            if "kind" not in self.meta:
                self.meta["kind"] = "post" if self.pages_dir.name == "posts" else "page"
            if tz_name := self._meta.get("tz"):
                self._meta["tz"] = ZoneInfo(tz_name)
            else:
                self._meta["tz"] = timezone.utc
        return self._meta

    def flush(self):
        """Discard any cached posts, so next call to pages() loads them afresh."""
        self._pages = None

    def pages(self):
        kind = self.kind
        if self._pages is None:
            self._pages = []

            field_lookups = {}
            for suffix, parse in ("yaml", yaml_parse), ("json", json_parse):
                for lookup_path in self.pages_dir.glob(f"*.field.{suffix}"):
                    # The file id.fields.yaml is used to provide a map from page name to id field value.
                    field_name = lookup_path.name.removesuffix(f".field.{suffix}")
                    schema = MapPattern(Str(), page_schema.get_validator(field_name))
                    lookup_text = lookup_path.read_text(encoding="UTF-8")
                    lookup = parse(lookup_text, schema)
                    field_lookups[field_name] = lookup

            page_lookup = {}
            for suffix in ".markdown", ".md":
                for page_path in self.pages_dir.rglob(f"*{suffix}"):
                    name = str(page_path.relative_to(self.pages_dir))
                    name = name.removesuffix(suffix)
                    page = Page.from_file(name, page_path, tz=self.tz)

                    published = page.meta.get("published")
                    is_draft = (
                        published > self.now if published else self.kind == "post"
                    )
                    if is_draft:
                        if self.include_drafts:
                            page.meta["is_draft"] = True
                        else:
                            continue
                    page.meta["kind"] = kind
                    page.meta["site"] = self.meta

                    # Add metadata from lookups
                    for field_name, field_lookup in field_lookups.items():
                        if field_value := field_lookup.get(page.name):
                            if (
                                field_name in page.meta
                                and page.meta[field_name] != field_value
                            ):
                                raise Exception(
                                    f"{page.name}: {field_name}: defined in both page and {field_name}.field.yaml"
                                )
                            page.meta[field_name] = field_value

                    self._pages.append(page)
                    page_lookup[page.name] = page

            for sufix, parse in ("yaml", yaml_parse), ("json", json_parse):
                for meta_path in self.pages_dir.rglob(f"*.{sufix}"):
                    page_name, dot, field_name = (
                        str(meta_path.relative_to(self.pages_dir))
                        .removesuffix(f".{sufix}")
                        .rpartition(".")
                    )
                    if dot and (page := page_lookup.get(page_name)):
                        if (
                            page.meta.get(field_name)
                            and page.meta[field_name] != field_value
                        ):
                            raise Exception(
                                f"{page.name}: {field_name}: defined in both page and {meta_path}"
                            )
                        subschema = page_schema.get_validator(field_name)
                        if subschema:
                            field_text = meta_path.read_text(encoding="UTF-8")
                            field_value = parse(field_text, subschema)
                            page.meta[field_name] = field_value

            self._pages.sort(key=lambda page: page.name)

            # Add ordinals & links
            prev = None
            for index, page in enumerate(self._pages):
                if "ordinal" not in page.meta:
                    page.meta["ordinal"] = 1 + index
                if prev:
                    page.links.append(
                        Link(
                            "prev",
                            url_relative_to(prev.href, page.href),
                            prev.meta["title"],
                            ordinal=prev.meta["ordinal"],
                        )
                    )
                    prev.links.append(
                        Link(
                            "next",
                            url_relative_to(page.href, prev.href),
                            page.meta["title"],
                            ordinal=page.meta["ordinal"],
                        )
                    )
                prev = page

        return self._pages


def yaml_parse(field_text: str, subschema, label=None):
    return yaml_load(field_text, subschema, label=label).data


def json_parse(field_text: str, subschema, label=None):
    # Parse as JSON (this raises ValueError if not well-formed).
    data = json.loads(field_text)
    # Validate as if StrictYaml.
    document = as_document(data)
    document.revalidate(subschema)
    return document.data


class Loader:
    """Loads pages from one or more directories full of Makrdown files."""

    class MissingMeta(Exception):
        pass

    sources: Sequence[Source]

    def __init__(
        self,
        pages_dirs: Sequence[Path | str],
        include_drafts: bool = False,
        now: datetime | None = None,
    ):
        self.sources = [
            Source(pages_dir, include_drafts, now) for pages_dir in pages_dirs
        ]

    @property
    def id(self) -> str:
        """Id for use in feed."""
        for source in self.sources:
            if result := source.id:
                return result
        raise self.MissingMeta("No source has an id")

    @property
    def title(self) -> str:
        """Title for use in feed."""
        for source in self.sources:
            if result := source.title:
                return result
        raise self.MissingMeta("No source has a title")

    @property
    def tz(self):
        """Time zone for use in feed."""
        for source in self.sources:
            if result := source.tz:
                return result

    @property
    def url(self):
        """URL that is the base of the blog, used to generate links to posts."""
        for source in self.sources:
            if result := source.url:
                return result

    @property
    def icon(self):
        """URL of a square image for inclusion in the Atom feed."""
        for source in self.sources:
            if result := source.icon:
                return result

    @property
    def logo(self):
        """URL of a rectangular (2:1) image for inclusion in the Atom feed."""
        for source in self.sources:
            if result := source.logo:
                return result

    def flush(self):
        """Force all pages to be reloaded."""
        for source in self.sources:
            source.flush()

    def pages(self) -> list[Page]:
        return [p for source in self.sources for p in source.pages()]

    def posts(self):
        """Pages that have ‘post’ nature."""
        posts = [
            p
            for source in self.sources
            if source.kind == "post"
            for p in source.pages()
        ]
        return posts


def datetime_naïve(d: datetime) -> bool:
    return d.tzinfo is None or d.tzinfo.utcoffset(d) is None
