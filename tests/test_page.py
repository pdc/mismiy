import unittest
from datetime import date, datetime, timezone
from textwrap import dedent
from uuid import UUID, uuid5

from babel import Locale

from mismiy.loader import Figure, Page, Person
from mismiy.mustache_utils import ExpandedDate
from mismiy.tagging import Tagging, TagInfo
from tests.mixins import TempDirMixin

en_GB = Locale("en", "GB")
some_tagging = Tagging()


class TestPageFromFile(TempDirMixin, unittest.TestCase):
    def test_pages_can_use_blank_line_syntax(self):
        file_content = dedent("""
            title: Lovely old syntax
            author: Some Guy

            Funny thing happend on the way to the circus.
            """).lstrip()
        file_path = self.dir_path / "2026-08-16-blankline.md"
        file_path.write_text(file_content)

        page = Page.from_file("2026-08-16-blankline", file_path, timezone.utc)

        self.assertEqual(
            page.name,
            "2026-08-16-blankline",
        )
        self.assertEqual(page.meta["title"], "Lovely old syntax")
        self.assertEqual(page.meta["author"], Person("Some Guy"))
        self.assertEqual(
            page.body,
            "Funny thing happend on the way to the circus.\n",
        )

    def test_pages_can_use_tripledash_syntax(self):
        file_content = dedent("""
            ---
            title: A new syntax
            author: Some Guy
            ---
            Funny thing happend on the way to the circus.
            """).lstrip()
        file_path = self.dir_path / "2026-08-16-tripledash.md"
        file_path.write_text(file_content)

        page = Page.from_file("2026-08-16-tripledash", file_path, timezone.utc)

        self.assertEqual(
            page.name,
            "2026-08-16-tripledash",
        )
        self.assertEqual(page.meta["title"], "A new syntax")
        self.assertEqual(page.meta["author"], Person("Some Guy"))
        self.assertEqual(
            page.body,
            "Funny thing happend on the way to the circus.\n",
        )


class TestPageContext(unittest.TestCase):
    def test_renders_markdown(self):
        post = Page("2024-05-05--hello", {"title": "Hello"}, "Hello, *world*!")

        result = post.context(en_GB, some_tagging)

        self.assertEqual(result["body_html"], "<p>Hello, <em>world</em>!</p>\n")

    def test_includes_meta_in_context(self):
        page = Page(
            "2024-05-05--hello",
            {"title": "Hello"},
            "Hello, *world*!",
        )
        tagging = Tagging()
        tagging.add(page)

        result = page.context(en_GB, some_tagging)

        # Then the context includes at least the following items:
        self.assertEqual(
            result,
            result
            | {
                "name": "2024-05-05--hello",
                "href": "2024-05-05--hello.html",
                "dotdotslash": "",
                "title": "Hello",
            },
        )

    def test_includes_data_json(self):
        page = Page(
            "2026-06-21-hello",
            {"title": "Hello", "data": {"@context": "https://schema.org/"}},
            "Hello, *world*!",
        )

        result = page.context(en_GB, some_tagging)

        # Then the context includes data_json:
        self.assertEqual(
            result["data_json"],
            '{\n    "@context": "https://schema.org/"\n}',
        )

    def test_adds_tag_info_to_context_when_tagged(self):
        page = Page(
            "2024-05-05--hello",
            {"title": "Hello", "tags": ["Some tag"]},
            "Hello, *world*!",
        )
        tagging = Tagging()
        tagging.add(page)

        locale = en_GB
        result = page.context(locale, tagging)

        # Then the context includes at least the following items:
        self.assertEqual(
            result["tags"],
            [TagInfo("Some tag", "tagged/sometag.html", 1)],
        )

    def test_converts_datetime_to_dict(self):
        post = Page(
            "2024-05-19--hello",
            {
                "title": "Hello",
                "published": datetime(2024, 9, 7),
            },
            "Hello, *world*!",
        )

        locale = en_GB
        result = post.context(locale, some_tagging)

        # Then the context includes the date broken in to formatted parts.
        self.assertEqual(
            result["published"], ExpandedDate(locale, datetime(2024, 9, 7))
        )

    def test_dotdotslash_when_slahes_in_name(self):
        post = Page("2024/05/05/hello", {"title": "Hello"}, "Hello, *world*!")

        result = post.context(en_GB, some_tagging)

        # Then the dotdotslash item is the path back to the root of the posts.
        self.assertEqual(result["dotdotslash"], "../../../")


class TestPageReference(unittest.TestCase):
    def test_includes_meta_with_dates(self):
        published = date(2026, 8, 28)
        page = Page(
            "2026/08/28/so",
            {"title": "Title of page", "published": published},
            "Content of page",
        )

        locale = en_GB
        result = page.reference(locale, some_tagging)

        self.assertEqual(result["title"], "Title of page")
        self.assertEqual(result["published"], ExpandedDate(locale, date(2026, 8, 28)))
        self.assertEqual(result["href"], "2026/08/28/so.html")

    def test_includes_tag_info(self):
        published = date(2026, 8, 28)
        page = Page(
            "2026/08/28/so",
            {
                "title": "Title of page",
                "published": published,
                "tags": ["supple", "pliant"],
            },
            "Content of page",
        )
        tagging = Tagging()
        tagging.add(page)

        locale = en_GB
        result = page.reference(locale, tagging, omit_dot_html=False)

        self.assertCountEqual(
            result["tags"],
            [
                TagInfo("supple", "tagged/supple.html", 1),
                TagInfo("pliant", "tagged/pliant.html", 1),
            ],
        )
        self.assertEqual(result["href"], "2026/08/28/so.html")

    def test_omits_dot_html(self):
        published = date(2026, 8, 28)
        page = Page(
            "2026/08/28/so",
            {
                "title": "Title of page",
                "published": published,
                "tags": ["supple"],
            },
            "Content of page",
        )
        tagging = Tagging()
        tagging.add(page)

        result = page.reference(en_GB, tagging, omit_dot_html=True)

        self.assertEqual(
            result["tags"],
            [TagInfo("supple", "tagged/supple", 1)],
        )
        self.assertEqual(result["href"], "2026/08/28/so")


class TestPageFigures(unittest.TestCase):
    def test_uses_src_and_srcset_if_supplied(self):
        page = Page(
            "2026/03/14/pi-day",
            {
                "figures": [
                    {
                        "id": "xyz",
                        "src": "foo.png",
                        "srcset": "foo.2x.png 2x, foo.3x.png 3x",
                        "width": 480,
                        "height": 270,
                    },
                ]
            },
            "Hello world",
        )

        result = page.context(en_GB, some_tagging)

        # Then metadata fields are converted to HTML.
        actual = result["figures"][0]
        self.assertEqual(actual.id, "xyz")
        self.assertEqual(actual.src, "foo.png")
        self.assertEqual(actual.srcset, "foo.2x.png 2x, foo.3x.png 3x")
        self.assertEqual(actual.width, 480)
        self.assertEqual(actual.height, 270)
        # And the figures are also exposed indexed by id.
        self.assertEqual(result["figures_by_id"]["xyz"], actual)

    def test_renders_markdown_in_figure_caption_and_description(self):
        page = Page(
            "2026/03/14/pi-day",
            {
                "figures": [
                    {
                        "src": "foo.png",
                        "caption": "Football on **oranges**",
                        "description": "Twenty-two _tiny_ footballers playing a game on the surface of an orange.",
                    },
                ]
            },
            "Hello world",
        )

        result = page.context(en_GB, some_tagging)

        # Then metadata fields are converted to HTML.
        actual = result["figures"][0]
        self.assertEqual(actual.caption_html, "Football on <strong>oranges</strong>")
        self.assertEqual(
            actual.description_html,
            "Twenty-two <em>tiny</em> footballers playing a game on the surface of an orange.",
        )

    def test_generates_srcset_from_multiple_src(self):
        page = Page(
            "2026/03/14/pi-day",
            {
                "figures": [
                    {
                        "src": {
                            "1x": "bar.600.png",
                            "2x": "bar.1200.png",
                            "3x": "bar.1800.png",
                        },
                    },
                ]
            },
            "Hello world",
        )

        result = page.context(en_GB, some_tagging)

        # Then the 1x image is used for the src.
        self.assertEqual(result["figures"][0].src, "bar.600.png")
        # And the srcset combines all the other src entries.
        self.assertEqual(
            result["figures"][0].srcset, "bar.1800.png 3x, bar.1200.png 2x"
        )

    def test_invents_id_field_for_figures_lacking_one(self):
        page = Page(
            "2026/03/14/pi-day",
            {
                "figures": [
                    {"src": "foo.jpeg"},
                    {"id": "max", "src": "bar.jpeg"},
                    {"src": "baz.jpeg"},
                ]
            },
            "Hello world",
        )

        result = page.context(en_GB, some_tagging, omit_dot_html=False)

        # Then the figures without ids have ids invented.
        self.assertEqual(
            result["figures"],
            [
                Figure(id="fig1", src_by_res={"1x": "foo.jpeg"}, omit_dot_html=False),
                Figure(id="max", src_by_res={"1x": "bar.jpeg"}, omit_dot_html=False),
                Figure(id="fig2", src_by_res={"1x": "baz.jpeg"}, omit_dot_html=False),
            ],
        )

    def test_passes_on_omit_dot_html_flag(self):
        page = Page("2026-11-22-md", {"figures": [{"src": "foo.jpeg"}]}, "Hello world")

        result = page.context(en_GB, some_tagging, omit_dot_html=True)

        # Then the figures without ids have ids invented.
        self.assertEqual(
            result["figures"],
            [
                Figure(id="fig1", src_by_res={"1x": "foo.jpeg"}, omit_dot_html=True),
            ],
        )


class TestFigure(unittest.TestCase):

    def test_munges_links_in_context_and_description(self):
        figure = Figure(
            "x",
            {"1x": "png.gif"},
            "See [here](here.md)",
            "See [there](there.md)",
            omit_dot_html=False,
        )

        self.assertEqual(figure.caption_html, 'See <a href="here.html">here</a>')
        self.assertEqual(figure.description_html, 'See <a href="there.html">there</a>')


class TestPostId(unittest.TestCase):
    def test_can_make_id_relative_to_uuid(self):
        post = Page("2024-05-25-hello", {"title": "Hello"}, "Hello, *world*!")

        self.assertEqual(
            post.make_id("urn:uuid:6f84b6fb-779e-5599-8a07-c133c2d6bd47"),
            f"urn:uuid:{uuid5(UUID('6f84b6fb-779e-5599-8a07-c133c2d6bd47'), '2024-05-25-hello')}",
        )

    def test_can_make_id_relative_to_tag(self):
        post = Page("2024-05-25-hello", {"title": "Hello"}, "Hello, *world*!")

        self.assertEqual(
            post.make_id("tag:alleged.org.uk,2024:mismiy:test"),
            "tag:alleged.org.uk,2024:mismiy:test:2024-05-25-hello",
        )

    def test_can_make_id_relative_to_http(self):
        post = Page("2024-05-25-hello", {"title": "Hello"}, "Hello, *world*!")

        self.assertEqual(
            post.make_id("http://some.example/foo/bar"),
            "http://some.example/foo/bar/2024-05-25-hello",
        )

    def test_treats_id_in_meta_as_canonical(self):
        post = Page(
            "2024-05-25-hello",
            {"title": "Hello", "id": "tag:alleged.org.uk,2024:mismiy:test:1234"},
            "Hello, *world*!",
        )

        self.assertEqual(
            post.make_id("http://some.example/foo/bar"),
            "tag:alleged.org.uk,2024:mismiy:test:1234",
        )


class TestPageHrefMunging(unittest.TestCase):
    def test_renders_html_as_paragraph_sequence(self):
        # This just belatedly confirms we're using a Markdown formatter.

        page = Page("a", {}, "Hello world!\n\nHaving a great time!")
        result = page.body_html()

        self.assertEqual(
            result,
            dedent("""\
                <p>Hello world!</p>
                <p>Having a great time!</p>
                """),
        )

    def test_omits_dot_html_for_relative_hrefs(self):
        page = Page(
            "a",
            {},
            dedent("""\
                See [here](https://bad.example/here.html) for more.

                Go [there](there.html) for less.
                Be [where](./where.html) for fewer.
                """),
        )
        result = page.body_html(omit_dot_html=True)

        self.assertEqual(
            result,
            dedent("""\
                <p>See <a href="https://bad.example/here.html">here</a> for more.</p>
                <p>Go <a href="there">there</a> for less.
                Be <a href="./where">where</a> for fewer.</p>
                """),
        )

    def test_replaces_markdown_suffixes_with_html(self):
        page = Page(
            "a",
            {},
            dedent("""\
                Go [there](there.md) for less.
                Be [where](./where.markdown) for fewer.
                """),
        )
        result = page.body_html(omit_dot_html=False)

        self.assertEqual(
            result,
            dedent("""\
                <p>Go <a href="there.html">there</a> for less.
                Be <a href="./where.html">where</a> for fewer.</p>
                """),
        )

    def test_strips_markdown_suffixes_when_omit_dot_html(self):
        page = Page(
            "a",
            {},
            dedent("""\
                Go [there](there.md) for less.
                Be [where](./where.markdown) for fewer.
                """),
        )
        result = page.body_html(omit_dot_html=True)

        self.assertEqual(
            result,
            dedent("""\
                <p>Go <a href="there">there</a> for less.
                Be <a href="./where">where</a> for fewer.</p>
                """),
        )
