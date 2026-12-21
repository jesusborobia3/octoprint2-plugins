import csv
import json
import re
import unittest
import xml.dom.minidom
from html.parser import HTMLParser
from pathlib import Path
from tempfile import TemporaryDirectory

from probe.site import build, feed, page


def plug(i, v="no-new-errors", **kw):
    return {"id": i, "title": i.upper(), "homepage": "https://x.org/?a=1&b=2", "page": None, "abandoned": False, "instances": 1200,
            "verdict": v, "reason": "it loads", "errors": [], "version": "1.0", **kw}


def data(*plugins):
    return {"generated": "2026-12-17", "old": "1.11.8", "new": "2.0.3", "plugins": list(plugins)}


class Site(unittest.TestCase):
    def test_build_shows_only_the_latest_change_for_each_plugin(self):
        sample = data(plug("a"), plug("b", "broken"), plug("c"))
        events = [
            {"id": "a", "title": "A", "date": "2026-12-01", "from": "errors", "to": "broken"},
            {"id": "b", "title": "B", "date": "2026-12-08", "from": "no-new-errors", "to": "broken"},
            {"id": "a", "title": "A", "date": "2026-12-15", "from": "broken", "to": "no-new-errors"},
        ]
        with TemporaryDirectory() as directory:
            source, out = Path(directory), Path(directory) / "site"
            for name, value in (("index", sample), ("links", {}), ("events", events)):
                (source / f"{name}.json").write_text(json.dumps(value))
            build(source, out)
            html = (out / "index.html").read_text()
            self.assertEqual((out / "feed.xml").read_text(), feed(events))

        def result(document, plugin):
            return document.split(f'<tr id="{plugin}"', 1)[1].split("</tr>", 1)[0]

        self.assertIn("Changed on 2026-12-15, before: Breaks", result(html, "a"))
        self.assertIn("Changed on 2026-12-08, before: No new errors", result(html, "b"))
        self.assertNotIn("2026-12-01", html)
        self.assertEqual(result(html, "c"), result(page(sample), "c"))

    def test_build_exports_csv_with_spreadsheet_safe_text(self):
        sample = data(plug("a", title="= Plain title", version="+v1", reason='With "quotes", and a newline\nnext'),
                      plug("b", title="Español", reason="  - Not a formula", homepage="@homepage"))
        with TemporaryDirectory() as directory:
            source, out = Path(directory) / "input", Path(directory) / "site"
            source.mkdir()
            (source / "index.json").write_text(json.dumps(sample), encoding="utf-8")
            (source / "links.json").write_text("{}", encoding="utf-8")
            (source / "events.json").write_text("[]", encoding="utf-8")
            build(source, out)
            with (out / "index.csv").open(encoding="utf-8", newline="") as stream:
                reader = csv.DictReader(stream)
                self.assertEqual(reader.fieldnames, ["id", "title", "version", "instances", "verdict", "reason", "homepage"])
                a, b = list(reader)
            self.assertEqual(a, {"id": "a", "title": "'= Plain title", "version": "'+v1", "instances": "1200",
                                 "verdict": "no-new-errors", "reason": 'With "quotes", and a newline\nnext',
                                 "homepage": "https://x.org/?a=1&b=2"})
            self.assertEqual((b["title"], b["reason"], b["homepage"]), ("Español", "'  - Not a formula", "'@homepage"))
            self.assertIn('href="index.csv"', (out / "index.html").read_text())
            self.assertEqual((out / "index.json").read_bytes(), (source / "index.json").read_bytes())
            self.assertTrue((out / "feed.xml").is_file())

    def test_everything_is_escaped(self):
        x = '"><script>alert(1)</script>'
        html = page(data(plug("a", "errors", title=x, version=x, old_error=x, detail=x,
                              errors=[{"message": x, "where": x, "context": x}])))
        self.assertNotIn("<script>alert", html)

    def test_rows_have_anchors_and_broken_ones_go_first(self):
        html = page(data(plug("big", instances=9000), plug("Small", "broken", instances=1)))
        self.assertLess(html.index('id="small"'), html.index('id="big"'))
        self.assertIn("<strong>1 plugin breaks or logs new errors", html)
        self.assertIn("1 loads without new errors", html)

    def test_summary_uses_each_verdict_count(self):
        empty = page(data())
        self.assertIn("0 plugins break or log new errors", empty)
        self.assertNotIn("Installing 0", empty)
        self.assertIn("0 load without new errors", empty)

        mixed = page(data(plug("a", "errors"), plug("b", "broken"), plug("c", "downgrades")))
        self.assertIn("2 plugins break or log new errors", mixed)
        self.assertIn("Installing 1 other replaces", mixed)

        pairs = page(data(plug("a", "downgrades"), plug("b", "downgrades"), plug("c"), plug("d")))
        self.assertIn("Installing 2 others replaces", pairs)
        self.assertIn("2 load without new errors", pairs)

    def test_comm_hint(self):
        err = {"message": "AttributeError: module 'octoprint.util' has no attribute 'comm'", "where": None, "context": ""}
        self.assertIn("one line", page(data(plug("a", "errors", errors=[err]))))
        self.assertNotIn("one line", page(data(plug("a"))))

    def test_links_only_while_there_is_a_problem(self):
        links = {"a": [{"url": "https://github.com/x/y/pull/1", "text": "Fix <proposed>"}]}
        bad = page(data(plug("a", "broken")), links)
        self.assertIn('href="https://github.com/x/y/pull/1">Fix &lt;proposed&gt;', bad)
        self.assertIn("1 of the plugins with problems has a fix", bad)
        good = page(data(plug("a")), links)
        self.assertNotIn("y/pull/1", good)
        self.assertNotIn("of the plugins with problems", good)

    def test_links_file(self):
        root = Path(__file__).resolve().parent.parent / "data"
        ids = {p["id"] for p in json.loads((root / "index.json").read_text())["plugins"]}
        for i, xs in json.loads((root / "links.json").read_text()).items():
            self.assertIn(i, ids)
            for x in xs:
                self.assertEqual(set(x), {"url", "text"})
                self.assertTrue(re.fullmatch(r"https://github\.com/[\w.-]+/[\w.-]+/(issues|pull)/\d+", x["url"]), x["url"])

    def test_html_is_balanced(self):
        stack, test = [], self

        class P(HTMLParser):
            def handle_starttag(self, tag, attrs):
                if tag not in ("meta", "link", "br", "input"):
                    stack.append(tag)

            def handle_endtag(self, tag):
                test.assertEqual(stack.pop(), tag)

        P().feed(page(data(plug("a"), plug("b", "already-broken", old_error="x"))))
        self.assertEqual(stack, [])

    def test_feed_is_xml(self):
        xml.dom.minidom.parseString(feed([{"date": "2026-12-24", "id": "a", "title": "A & <b>", "from": "broken",
                                           "to": "no-new-errors", "version": "2"}]))
        xml.dom.minidom.parseString(feed([]))


if __name__ == "__main__":
    unittest.main()
