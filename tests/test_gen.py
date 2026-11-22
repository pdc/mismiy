import unittest
from datetime import datetime
from textwrap import dedent

from mismiy.gen import Gen
from mismiy.loader import Loader, Page, Person

from .mixins import TempDirMixin


class TestGen(TempDirMixin, unittest.TestCase):
    def setUp(self):
        super().setUp()

        self.posts_dir = self.dir_path / "posts"
        self.posts_dir.mkdir()
        (self.posts_dir / "META.yaml").write_text(dedent("""
            id: tag:alleged.org.uk,2024:mismiy:test
            title: Test blog
            url: https://mismiy.example/test/
            tz: Europe/London
            icon: https://mismiy.text/icon.png
            logo: https://mismiy.text/logo.png
            """))

        self.pages_dir = self.dir_path / "pages"
        self.pages_dir.mkdir()

        # We use contrived templates to show data is included in the context
        self.tpl_dir = self.dir_path / "tpl"
        self.tpl_dir.mkdir()
        self.add_tpl("post.html", "Default post template")
        self.add_tpl("page.html", "Default page template")
        self.add_tpl("index.html", "Index template")
        self.add_tpl("tagged.html", "Tagged template")

        self.pub_dir = self.dir_path / "pub"
        self.loader = Loader([self.posts_dir, self.pages_dir])

    def test_render_post(self):
        self.add_post("2024-05-04-earlier", 'title: "Soon: Hello"\n\nComing soon!')
        self.add_post("2024-05-05-hello", "title: Hello\n\nHello, World!")
        self.add_post("2025-12-17-later", "title: Later\n\nBeen a while!")
        self.add_tpl(
            "post.html",
            "<!DOCTYPE html><title>{{ title }}</title><body>\n"
            "<h1>{{ title }}</h1>\n"
            "{{{body_html}}}\n"
            '{{#links_by_rel}}{{#prev}}<a href="{{href}}">{{title}}</a>{{/prev}}{{/links_by_rel}}\n'
            '{{#links_by_rel.next}}Next: <a href="{{href}}">{{title}}</a>{{/links_by_rel.next}}\n'
            "{{> footer.html }}</body>\n",
        )
        self.add_tpl("footer.html", "<aside>Footer</aside>\n")

        gen = Gen(self.tpl_dir)
        gen.render_pages(self.loader, self.pub_dir)

        html_path = self.pub_dir / "2024-05-05-hello.html"
        self.assertTrue(html_path.exists())
        self.assertEqual(
            html_path.read_text(),
            "<!DOCTYPE html><title>Hello</title><body>\n"
            "<h1>Hello</h1>\n"
            "<p>Hello, World!</p>\n\n"
            '<a href="2024-05-04-earlier.html">Soon: Hello</a>\n'
            'Next: <a href="2025-12-17-later.html">Later</a>\n'
            "<aside>Footer</aside>\n"
            "</body>\n",
        )

    def test_render_page(self):
        self.add_page("about", "title: Hello\n\nHello, World!")
        self.add_tpl(
            "page.html",
            dedent("""\
                <!DOCTYPE html><title>{{ title }}</title><body>
                <h1>{{ title }}</h1>
                {{{body_html}}}
                {{> footer.html }}</body>
                """),
        )
        self.add_tpl("footer.html", "<aside>Footer</aside>\n")

        gen = Gen(self.tpl_dir)
        gen.render_pages(self.loader, self.pub_dir)

        html_path = self.pub_dir / "about.html"
        self.assertTrue(html_path.exists())
        self.assertEqual(
            html_path.read_text(),
            dedent("""\
                <!DOCTYPE html><title>Hello</title><body>
                <h1>Hello</h1>
                <p>Hello, World!</p>

                <aside>Footer</aside>
                </body>
                """),
        )

    def test_replaces_md_with_html_in_relative_links(self):
        self.add_tpl("page.html", "{{{body_html}}}")
        self.add_page(
            "a",
            dedent("""\
            ---
            title: a
            ---
            So [hello](world.md) is a link.

            Other link [greetings](https://foo.example/foo.md).
            """),
        )

        gen = Gen(self.tpl_dir)
        gen.render_pages(self.loader, self.pub_dir)

        html_path = self.pub_dir / "a.html"
        self.assertTrue(html_path.exists())
        self.assertEqual(
            html_path.read_text(),
            dedent("""\
                <p>So <a href="world.html">hello</a> is a link.</p>
                <p>Other link <a href="https://foo.example/foo.md">greetings</a>.</p>
                """),
        )

    def test_strips_md_when_omit_dot_html(self):
        self.add_tpl("page.html", "{{{body_html}}}")
        self.add_page(
            "a",
            dedent("""\
            ---
            title: a
            ---
            So [hello](world.md) is a link.

            Other link [greetings](https://foo.example/foo.md).
            """),
        )

        gen = Gen(self.tpl_dir, omit_dot_html=True)
        gen.render_pages(self.loader, self.pub_dir)

        html_path = self.pub_dir / "a.html"
        self.assertTrue(html_path.exists())
        self.assertEqual(
            html_path.read_text(),
            dedent("""\
                <p>So <a href="world">hello</a> is a link.</p>
                <p>Other link <a href="https://foo.example/foo.md">greetings</a>.</p>
                """),
        )

    def test_render_page_with_tags(self):
        self.add_page("about", "title: Hello\ntags:\n- food\n\nHello, World!")
        self.add_tpl(
            "page.html",
            "<h1>{{ title }}</h1>\n"
            "{{{body_html}}}\n"
            '{{#tags}}<a href="{{href}}">{{label}} ({{count}})</a>{{/tags}}\n'
            "</body>\n",
        )
        self.add_tpl("footer.html", "<aside>Footer</aside>\n")

        gen = Gen(self.tpl_dir)
        gen.render_pages(self.loader, self.pub_dir)

        html_path = self.pub_dir / "about.html"
        self.assertTrue(html_path.exists())
        self.assertEqual(
            html_path.read_text(),
            "<h1>Hello</h1>\n"
            "<p>Hello, World!</p>\n\n"
            '<a href="tagged/food.html">food (1)</a>\n'
            "</body>\n",
        )

    def test_render_page_with_figure(self):
        # Given a page that defines figures & has a reference to one …
        self.add_page(
            "foo",
            """title: Foo Title
figures:
 - src: pic/foo.png
   caption: caption for foo
   width: 1920
   height: 1080

Hello, world

![foo alt text](fig1)

The end.
""",
        )
        self.add_tpl(
            "page.html",
            """
<h1>{{title}}</h1>
{{{body_html}}}""",
        )
        self.add_tpl(
            "figure.html",
            """<figure>
    <img src="{{src}}" alt="{{alt}}" width={{width}} height={{height}}>
    <caption>{{{caption_html}}}</caption>
</figure>
""",
        )

        gen = Gen(self.tpl_dir)
        gen.render_pages(self.loader, self.pub_dir)

        html_path = self.pub_dir / "foo.html"
        self.assertEqual(
            html_path.read_text(),
            """
<h1>Foo Title</h1>
<p>Hello, world</p>
<figure>
    <img src="pic/foo.png" alt="foo alt text" width=1920 height=1080>
    <caption>caption for foo</caption>
</figure>
<p>The end.</p>
""",
        )

    def test_render_page_with_data_with_date(self):
        # Given a page that defines data and renders it …
        self.add_page(
            "foo",
            """title: Foo Title
data:
    name: Sir David Attenborough
    birthday: 1926-05-08

Let me tell you a story …
""",
        )
        self.add_tpl(
            "page.html",
            """
<h1>{{title}}</h1>
{{{body_html}}}
{{#data}}
<p>
{{name}}, born {{#birthday}}{{#as_date}}{{day}} {{month_name}} {{year}}{{/as_date}}{{/birthday}}
</p>
{{/data}}
""",
        )

        gen = Gen(self.tpl_dir)
        gen.render_pages(self.loader, self.pub_dir)

        html_path = self.pub_dir / "foo.html"
        self.assertEqual(
            html_path.read_text(),
            """
<h1>Foo Title</h1>
<p>Let me tell you a story …</p>

<p>
Sir David Attenborough, born 8 May 1926
</p>
""",
        )

    def test_renders_index_page(self):
        self.add_post(
            "2024-05-05-hello",
            dedent("""
            ---
            title: Hello
            summary: Greeting time
            tags:
                - Frog
            ---
            Hello, World!
            """).lstrip(),
        )
        self.add_post(
            "2024-05-06-hello",
            dedent("""
            ---
            title: Greetings
            tags:
                - Sheep
                - Frog
            ---
            Greetings, World!
            """).lstrip(),
        )
        self.add_tpl(
            "index.html",
            dedent("""
                {{#links}}<link rel={{rel}} href="{{href}}"{{#type}} type="{{type}}"{{/type}}>
                {{/links}}
                <ul>
                    {{#reverse_chronological}}
                    <li>
                        <a href="{{href}}">{{ title }}{{#summary}} • {{.}}{{/summary}}</a>
                        {{#tags}}
                        <a href="{{href}}">{{label}} ({{count}})</a>
                        {{/tags}}
                    </li>
                    {{/reverse_chronological}}
                </ul>
                <h2>Tags</h2>
                <ul>
                    {{#tags}}
                    <a href="{{href}}">{{label}} ({{#count}}{{#plural}}{{#one}}{{number}} post{{/one}}{{#other}}{{number}} posts{{/other}}{{/plural}}{{/count}})</a>
                    {{/tags}}
                </ul>
                """).lstrip(),
        )

        gen = Gen(self.tpl_dir)
        gen.render_pages(self.loader, self.pub_dir)

        # Then the index shows the most recent item first.
        html_path = self.pub_dir / "index.html"
        self.assertTrue(html_path.exists())
        self.assertEqual(
            html_path.read_text(),
            dedent("""
                <link rel=alternate href="feed.atom" type="application/atom+xml">
                <ul>
                    <li>
                        <a href="2024-05-06-hello.html">Greetings</a>
                        <a href="tagged/frog.html">Frog (2)</a>
                        <a href="tagged/sheep.html">Sheep (1)</a>
                    </li>
                    <li>
                        <a href="2024-05-05-hello.html">Hello • Greeting time</a>
                        <a href="tagged/frog.html">Frog (2)</a>
                    </li>
                </ul>
                <h2>Tags</h2>
                <ul>
                    <a href="tagged/frog.html">Frog (2 posts)</a>
                    <a href="tagged/sheep.html">Sheep (1 post)</a>
                </ul>
                """).lstrip(),
        )

    def test_renders_index_page_sans_dot_html(self):
        # Given the same setup as the previous test …
        self.add_post("2024-05-05-hello", "title: Hello\n\nHello, World!")
        self.add_post("2024-05-06-hello", "title: Greetings\n\nGreetings, World!")
        self.add_tpl(
            "index.html",
            '{{#links}}<link rel={{rel}} href="{{href}}"{{#type}} type="{{type}}"{{/type}}>\n{{/links}}\n'
            "<ul>\n"
            "  {{# reverse_chronological }}\n"
            '  <li><a href="{{ href }}">{{ title }}</a></li>\n'
            "  {{/ reverse_chronological }}\n"
            "</ul>\n",
        )
        # And a template for posts …
        self.add_tpl(
            "post.html",
            '{{#links}}<link rel={{rel}} href="{{href}}"{{#type}} type="{{type}}"{{/type}}>\n{{/links}}\n'
            "<ul>\n"
            "  {{#links_by_rel.prev}}\n"
            '  <li><a href="{{href}}" rel={{rel}}>{{title}}</a></li>\n'
            "  {{/links_by_rel.prev}}\n"
            "</ul>\n",
        )

        # When generated with the omit-tot-html flag …
        gen = Gen(self.tpl_dir, omit_dot_html=True)
        gen.render_pages(self.loader, self.pub_dir)

        # Then the links in the index page omit the .html.
        html_path = self.pub_dir / "index.html"
        self.assertTrue(html_path.exists())
        self.assertEqual(
            html_path.read_text(),
            '<link rel=alternate href="feed.atom" type="application/atom+xml">\n'
            "<ul>\n"
            '  <li><a href="2024-05-06-hello">Greetings</a></li>\n'
            '  <li><a href="2024-05-05-hello">Hello</a></li>\n'
            "</ul>\n",
        )
        # And the links in the post page omits .html.
        html_path = self.pub_dir / "2024-05-06-hello.html"
        self.assertTrue(html_path.exists())
        self.assertEqual(
            html_path.read_text(),
            '<link rel=prev href="2024-05-05-hello">\n'
            "<ul>\n"
            '  <li><a href="2024-05-05-hello" rel=prev>Hello</a></li>\n'
            "</ul>\n",
        )

    def test_renders_index_page_with_text(self):
        self.add_post("2024-05-05-hello", "title: Hello\n\nHello, World!")
        self.add_post("2024-05-06-hello", "title: Greetings\n\nGreetings, World!")
        self.add_tpl(
            "index.html",
            """{{#links}}<link rel={{rel}} href="{{href}}"{{#type}} type="{{type}}"{{/type}}>\n{{/links}}
<article>
{{{body_html}}}</article>
<ul>
  {{# reverse_chronological }}
  <li><a href="{{ href }}">{{ title }}</a></li>
 {{/ reverse_chronological }}
</ul>
""",
        )
        self.add_page("index", "title: Welcome\n\nHello, world!")

        gen = Gen(self.tpl_dir)
        gen.render_pages(self.loader, self.pub_dir)

        # Then the index shows the most recent item first.
        html_path = self.pub_dir / "index.html"
        self.assertTrue(html_path.exists())
        self.assertEqual(
            html_path.read_text(),
            """<link rel=alternate href="feed.atom" type="application/atom+xml">
<article>
<p>Hello, world!</p>
</article>
<ul>
  <li><a href="2024-05-06-hello.html">Greetings</a></li>
  <li><a href="2024-05-05-hello.html">Hello</a></li>
</ul>
""",
        )

    def test_renders_tagged_page(self):
        self.add_post(
            "2024-05-05-hello", "title: Hello\ntags:\n- greeting\n\nHello, World!"
        )
        self.add_post(
            "2025-03-30-elephant",
            "title: Hello Elephants!\ntags:\n- pachyderms\n- greeting\n\nHello, Elephants!",
        )
        self.add_post(
            "2025-03-31-elephant",
            "title: Elephants\ntags:\n- pachyderms\n\nHere as some elephats.",
        )
        self.add_tpl(
            "tagged.html",
            "<h1>{{#tags}}{{^first}} + {{/first}}{{label}}{{/tags}}</h1>\n"
            "<ul>\n"
            "{{# reverse_chronological }}\n"
            '  <li><a href="{{ href }}">{{ title }}</a></li>\n'
            "{{/ reverse_chronological }}\n"
            "</ul>\n"
            "{{#has_narrowings}}\n"
            "<p>Narrowings:</p>\n"
            "<ul>\n"
            "{{#narrowings}}"
            '  <li><a href="{{dotdotslash}}{{href}}">{{label}} ({{count}})</a></li>\n'
            "{{/narrowings}}\n"
            "</ul>\n"
            "{{/has_narrowings}}\n",
        )

        gen = Gen(self.tpl_dir)
        gen.render_pages(self.loader, self.pub_dir)

        # Then the greetings page shows just pages tagged greetings.
        html_path = self.pub_dir / "tagged" / "greeting.html"
        self.assertTrue(html_path.exists())
        content = html_path.read_text()
        self.assertEqual(
            content,
            "<h1>greeting</h1>\n"
            "<ul>\n"
            '  <li><a href="2025-03-30-elephant.html">Hello Elephants!</a></li>\n'
            '  <li><a href="2024-05-05-hello.html">Hello</a></li>\n'
            "</ul>\n"
            "<p>Narrowings:</p>\n"
            "<ul>\n"
            '  <li><a href="../tagged/greeting+pachyderms.html">pachyderms (1)</a></li>\n'
            "</ul>\n",
        )
        # And the greeting+pachyderms page shows just the page with both tags.
        html_path = self.pub_dir / "tagged" / "greeting+pachyderms.html"
        self.assertTrue(html_path.exists())
        self.assertEqual(
            html_path.read_text(),
            "<h1>greeting + pachyderms</h1>\n"
            "<ul>\n"
            '  <li><a href="2025-03-30-elephant.html">Hello Elephants!</a></li>\n'
            "</ul>\n",
        )

    def test_renders_tagged_page_sans_dot_html(self):
        # Given same setup as previous test …
        self.add_post(
            "2024-05-05-hello", "title: Hello\ntags:\n- greeting\n\nHello, World!"
        )
        self.add_post(
            "2025-03-30-elephant",
            "title: Hello Elephants!\ntags:\n- pachyderms\n- greeting\n\nHello, Elephants!",
        )
        self.add_post(
            "2025-03-31-elephant",
            "title: Elephants\ntags:\n- pachyderms\n\nHere as some elephats.",
        )
        self.add_tpl(
            "tagged.html",
            "<h1>{{#tags}}{{^first}} + {{/first}}{{label}}{{/tags}}</h1>\n"
            "<ul>\n"
            "{{# reverse_chronological }}\n"
            '  <li><a href="{{ href }}">{{ title }}</a></li>\n'
            "{{/ reverse_chronological }}\n"
            "</ul>\n"
            "{{#has_narrowings}}\n"
            "<p>Narrowings:</p>\n"
            "<ul>\n"
            "{{#narrowings}}"
            '  <li><a href="{{dotdotslash}}{{href}}">{{label}} ({{count}})</a></li>\n'
            "{{/narrowings}}\n"
            "</ul>\n"
            "{{/has_narrowings}}\n",
        )
        self.add_tpl(
            "post.html",
            """\
<nav>
{{#tags}}
    <li><a href="{{dotdotslash}}{{href}}">{{label}} <span><rp>(</rp>{{count}}<rp>)</rp></span></a></li>
{{/tags}}
</nav>
""",
        )

        # When rendered with omit flag set …
        gen = Gen(self.tpl_dir, omit_dot_html=True)
        gen.render_pages(self.loader, self.pub_dir)

        # Then the links omit .html.
        self.assertEqual(
            (self.pub_dir / "tagged" / "greeting.html").read_text(),
            "<h1>greeting</h1>\n"
            "<ul>\n"
            '  <li><a href="2025-03-30-elephant">Hello Elephants!</a></li>\n'
            '  <li><a href="2024-05-05-hello">Hello</a></li>\n'
            "</ul>\n"
            "<p>Narrowings:</p>\n"
            "<ul>\n"
            '  <li><a href="../tagged/greeting+pachyderms">pachyderms (1)</a></li>\n'
            "</ul>\n",
        )
        self.assertEqual(
            (self.pub_dir / "2025-03-30-elephant.html").read_text(),
            """\
<nav>
    <li><a href="tagged/greeting">greeting <span><rp>(</rp>2<rp>)</rp></span></a></li>
    <li><a href="tagged/pachyderms">pachyderms <span><rp>(</rp>2<rp>)</rp></span></a></li>
</nav>
""",
        )

    def test_renders_static_files(self):
        static_dir = self.dir_path / "static"
        static_dir.mkdir()
        (static_dir / "man.css").write_text("body { font-family: Helvetica; }")

        gen = Gen(self.tpl_dir, static_dir)
        gen.render_pages(self.loader, self.pub_dir)

        self.assertEqual(
            (self.pub_dir / "man.css").read_text(), "body { font-family: Helvetica; }"
        )

    def test_skips_unpublished_posts(self):
        self.add_post("2024-05-19-drafty", "title: Drafty\n\nHello, world!")
        self.loader = Loader(
            [self.posts_dir], include_drafts=False, now=datetime(2024, 5, 18, 22, 18)
        )

        # When the site is generated before the publication date …
        gen = Gen(self.tpl_dir)
        gen.render_pages(self.loader, self.pub_dir)

        # Then the draft post is omitted.
        self.assertFalse((self.pub_dir / "2024-05-19-drafty.html").exists())
        # And there is no link from the index.
        self.assertNotRegex(
            (self.pub_dir / "index.html").read_text(), "2024-05-19-drafty.html"
        )

    def test_includes_unpublished_posts_if_drafts_mode(self):
        self.add_post("2024-05-19-drafty", "title: Drafty\n\nHello, world!")
        self.loader = Loader(
            [self.posts_dir], include_drafts=True, now=datetime(2024, 5, 18, 22, 18)
        )
        self.add_tpl(
            "index.html",
            '{{# reverse_chronological }}<a href="{{ href }}">{{ title }}</a>{{/ reverse_chronological }}',
        )

        # When the site is generated before the publication date with include_drafts true …
        gen = Gen(self.tpl_dir)
        gen.render_pages(self.loader, self.pub_dir)

        # Then the draft post is included.
        self.assertTrue((self.pub_dir / "2024-05-19-drafty.html").exists())
        # And there is a link from the index.
        index_html = (self.pub_dir / "index.html").read_text()
        self.assertRegex(index_html, r"2024-05-19-drafty\.html")

    def test_can_create_atom_entry(self):
        post = Page(
            "2024-05-25-atomic",
            {
                "title": "Atomic title",
                "published": datetime.fromisoformat("2024-05-25T00:00+01:00"),
                "author": Person("Alice de Winter", "https://dewinter.example/alice"),
                "summary": "Proof that 1 < 2",
            },
            "Atomic first paragraph.\n\nAtomic second paragraph.",
        )
        gen = Gen(self.tpl_dir)

        result = gen._atom_entry(self.loader, post)

        self.assertEqual(
            result.find("atom:id").text,
            "tag:alleged.org.uk,2024:mismiy:test:2024-05-25-atomic",
        )
        self.assertEqual(result.find("atom:title").text, "Atomic title")
        # Published is mandatory, and must have a timezone.
        # (Will have to check this test still works whe BST is over.)
        self.assertEqual(
            result.find("atom:published").text,
            "2024-05-25T00:00:00+01:00",
        )
        # Updated same as published (until we add a way to update it)
        self.assertEqual(
            result.find("atom:updated").text,
            "2024-05-25T00:00:00+01:00",
        )
        self.assertEqual(
            result.find("atom:author").to_string(),
            "<atom:author>\n"
            "  <atom:name>Alice de Winter</atom:name>\n"
            "  <atom:uri>https://dewinter.example/alice</atom:uri>\n"
            "</atom:author>\n",
        )
        # The content is escaped HTML.
        self.assertEqual(
            result.find("atom:content").to_string(),
            '<atom:content type="html">&lt;p&gt;Atomic first paragraph.&lt;/p&gt;\n'
            "&lt;p&gt;Atomic second paragraph.&lt;/p&gt;\n"
            "</atom:content>\n",
        )
        # And the summary is plain text.
        self.assertEqual(
            result.find("atom:summary").to_string(),
            "<atom:summary>Proof that 1 &lt; 2</atom:summary>\n",
        )
        # We assume feed.atom.xml is sibling to index.html
        self.assertEqual(
            result.find("atom:link", {"rel": "alternate"}).attrs,
            {"rel": "alternate", "href": "2024-05-25-atomic.html", "type": "text/html"},
        )

        # Future:
        # - Multiple authors
        # - Contrubutors
        # - Categories
        # - Summary (optional since we have content)

    def test_can_set_updated_in_metadata(self):
        post = Page(
            "2024-05-25-updated",
            {
                "title": "2024-05-25-updated title",
                "published": datetime.fromisoformat("2024-05-25T00:00+01:00"),
                "updated": datetime.fromisoformat("2024-05-26T17:48+01:00"),
                "author": Person("Bob McRobertson"),
            },
            "OK.",
        )
        gen = Gen(self.tpl_dir)

        result = gen._atom_entry(self.loader, post)

        self.assertEqual(result.find("atom:updated").text, "2024-05-26T17:48:00+01:00")

    def test_can_create_atom_feed(self):
        self.add_post("2024-05-24-fabulous", "title: Fabulous\n\nHello, world!")
        self.add_post(
            "2024-05-19-drafty", "title: Drafty\nupdated: 2024-05-26\n\nHello, world!"
        )

        gen = Gen(self.tpl_dir)
        result = gen._atom_feed(self.loader, page=1)

        # Then it is an XML doc with root `atom:feed`.
        self.assertEqual(result.etype, "atom:feed")
        self.assertEqual(
            result.attrs["xml:base"], "https://mismiy.example/test/feed.atom"
        )
        self.assertEqual(
            result.find("atom:link", {"rel": "self"}).attrs["href"],
            "https://mismiy.example/test/feed.atom",
        )
        # And it has the required Atom feed elements.
        self.assertEqual(result.find("atom:id").text, self.loader.id)
        self.assertEqual(result.find("atom:title").text, self.loader.title)
        self.assertEqual(result.find("atom:updated").text, "2024-05-26T00:00:00+01:00")
        # And it has optional Atom feed elements.
        self.assertEqual(result.find("atom:icon").text, "https://mismiy.text/icon.png")
        self.assertEqual(result.find("atom:logo").text, "https://mismiy.text/logo.png")
        # And contains entries in reverse chronological order.
        self.assertEqual(
            [
                e.find("atom:title").text
                for e in result.elements
                if e.etype == "atom:entry"
            ],
            ["Fabulous", "Drafty"],
        )

    def test_renders_figures_in_atom_feed(self):
        self.add_post(
            "2026-08-01-so",
            dedent("""
                title: My happy post
                figures:
                - id: xyzzy
                  src: /i/x.png

                Joy!

                ![Plugh](xyzzy)

                Happiness!
                """),
        )
        self.add_tpl("atom_figure.html", '<img src="{{src}}" alt="{{alt}}">')

        gen = Gen(self.tpl_dir)
        result = gen._atom_feed(self.loader, page=1)

        # Then the image tag has been expanded to include URL from front matter.
        entry_content = (
            result.find("atom:entry").find("atom:content", {"type": "html"}).text
        )
        self.assertIn('<img src="/i/x.png" alt="Plugh">', entry_content)

    # TODO Can create atom feed even if all the meta is omitted.

    def test_limits_feed_to_12_entries(self):
        # Given 15 posts …
        for i in range(1, 26):
            self.add_post(
                f"2024-05-{i:02d}-hello", f"title: Greetings from {i} May 2024\n\nOK!"
            )
        # And the generateor page size is 12 …
        gen = Gen(self.tpl_dir)
        gen.page_size = 12

        result = gen._atom_feed(self.loader, page=1)

        # Then it has the most recent 12 posts
        self.assertEqual(
            [
                e.find("atom:title").text
                for e in result.elements
                if e.etype == "atom:entry"
            ],
            [f"Greetings from {i} May 2024" for i in range(25, 13, -1)],
        )
        self.assertEqual(
            result.find("atom:link", {"rel": "next"}).attrs["href"], "feed-2.atom"
        )
        self.assertEqual(
            result.find("atom:link", {"rel": "last"}).attrs["href"], "feed-3.atom"
        )

        # When we ask for page 2
        result = gen._atom_feed(self.loader, page=2)

        # Then it has the next most recent 12 posts
        self.assertEqual(
            [
                e.find("atom:title").text
                for e in result.elements
                if e.etype == "atom:entry"
            ],
            [f"Greetings from {i} May 2024" for i in range(13, 1, -1)],
        )
        self.assertEqual(
            result.find("atom:link", {"rel": "first"}).attrs["href"], "feed.atom"
        )
        self.assertEqual(
            result.find("atom:link", {"rel": "previous"}).attrs["href"], "feed.atom"
        )
        self.assertEqual(
            result.find("atom:link", {"rel": "next"}).attrs["href"], "feed-3.atom"
        )

    def test_render_feed(self):
        self.add_post("2024-05-05-hello", "title: Hello\n\nHello, World!")
        self.add_post("2024-05-06-hello", "title: Greetings\n\nGreetings, World!")

        gen = Gen(self.tpl_dir)
        gen.render_pages(self.loader, self.pub_dir)

        feed_file = self.pub_dir / "feed.atom"
        self.assertTrue(feed_file.exists())
        self.assertRegex(
            feed_file.read_text(),
            r'.*<feed xml:base="https://mismiy.example/test/feed.atom" xmlns="http://www.w3.org/2005/Atom">.*',
        )

    def add_post(self, name: str, text: str):
        (self.posts_dir / f"{name}.md").write_text(text)

    def add_page(self, name: str, text: str):
        (self.pages_dir / f"{name}.md").write_text(text)

    def add_tpl(self, name: str, text: str):
        (self.tpl_dir / f"{name}").write_text(text)
