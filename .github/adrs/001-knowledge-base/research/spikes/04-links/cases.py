"""Made-up bases for the three link styles. The answers are written by hand, before any tool ran on them.

Usage: cases.py OUT   writes OUT/{markdown,wikilink,noext}/ and OUT/expected.json
Answers: ok, broken, none (this is not a link), external (a link this check does not follow).
Where an answer comes from: CM is the CommonMark or GFM text, URL is RFC 3986, HOUSE is only our own rule.
"""
import json, os, sys

FILES = {  # shared by all three bases; every case is one more page beside them
    "plain.md": "# Plain\n\n## Real heading\n\n## Twice\n\n## Twice\n", "a b.md": "# Space\n", "100%.md": "# Percent\n",
    "a+b.md": "# Plus\n", "paren(1).md": "# Paren\n", "uni-é.md": "# Unicode, composed\n", "Case.md": "# Case\n",
    "q?x.md": "# Question\n", "h#x.md": "# Hash\n", "v1.2.md": "# Dot\n", "noext": "a file without extension\n",
    "both.md": "# Both a page and a folder\n", "both/inner.md": "# Inner\n", "sub/page.md": "# Page\n",
    "sub/README.md": "# Sub\n", "one/same.md": "# Same\n", "two/deep/same.md": "# Same\n", "pic.png": "x", "empty/.keep": "",
}
T = "\x60"
DECOMPOSED = "e" + chr(0x301)
MARKDOWN = [  # id, text, answer, source
    ("inline-ok", "[x](plain.md)", "ok", "CM"),
    ("inline-missing", "[x](missing.md)", "broken", "CM"),
    ("dot-slash", "[x](./plain.md)", "ok", "URL"),
    ("up-and-down", "[x](sub/../plain.md)", "ok", "URL"),
    ("up-through-missing", "[x](nodir/../plain.md)", "ok", "URL"),
    ("title", '[x](missing.md "a title")', "broken", "CM"),
    ("empty", "[x]()", "ok", "URL"),
    ("space-raw", "[x](a b.md)", "none", "CM"),
    ("space-raw-missing", "[x](missing b.md)", "none", "CM"),
    ("space-encoded", "[x](a%20b.md)", "ok", "URL"),
    ("space-angle", "[x](<a b.md>)", "ok", "CM"),
    ("space-angle-missing", "[x](<missing b.md>)", "broken", "CM"),
    ("percent-encoded", "[x](100%25.md)", "ok", "URL"),
    ("percent-raw", "[x](100%.md)", "ok", "HOUSE"),
    ("plus", "[x](a+b.md)", "ok", "URL"),
    ("plus-is-no-space", "[x](a+b+c.md)", "broken", "URL"),
    ("paren-raw", "[x](paren(1).md)", "ok", "CM"),
    ("paren-raw-missing", "[x](missing(1).md)", "broken", "CM"),
    ("paren-escaped", "[x](paren\\(1\\).md)", "ok", "CM"),
    ("unicode-raw", "[x](uni-é.md)", "ok", "URL"),
    ("unicode-encoded", "[x](uni-%C3%A9.md)", "ok", "URL"),
    ("unicode-decomposed", f"[x](uni-{DECOMPOSED}.md)", "broken", "HOUSE"),
    ("case-differs", "[x](case.md)", "broken", "HOUSE"),
    ("query", "[x](plain.md?a=1)", "ok", "URL"),
    ("question-encoded", "[x](q%3Fx.md)", "ok", "URL"),
    ("question-raw", "[x](q?x.md)", "broken", "URL"),
    ("hash-encoded", "[x](h%23x.md)", "ok", "URL"),
    ("hash-raw", "[x](h#x.md)", "broken", "URL"),
    ("slash-encoded", "[x](sub%2Fpage.md)", "ok", "HOUSE"),
    ("ref-ok", "[x][r]\n\n[r]: plain.md", "ok", "CM"),
    ("ref-missing", "[x][r]\n\n[r]: missing.md", "broken", "CM"),
    ("ref-shortcut-missing", "[r]\n\n[r]: missing.md", "broken", "CM"),
    ("ref-unused", "text\n\n[r]: missing.md", "none", "CM"),
    ("ref-undefined", "[x][nope]", "none", "CM"),
    ("escaped", "\\[x](missing.md)", "none", "CM"),
    ("code-span", f"{T}[x](missing.md){T}", "none", "CM"),
    ("code-span-double", f"{T}{T}a {T} [x](missing.md){T}{T}", "none", "CM"),
    ("code-span-two-lines", f"{T}a\n[x](missing.md){T}", "none", "CM"),
    ("code-fence", f"{T*3}\n[x](missing.md)\n{T*3}", "none", "CM"),
    ("code-fence-tilde", "~~~\n[x](missing.md)\n~~~", "none", "CM"),
    ("code-fence-long", f"{T*4}\n{T*3}\n[x](missing.md)\n{T*3}\n{T*4}", "none", "CM"),
    ("code-fence-in-list", f"- a\n\n  {T*3}\n  [x](missing.md)\n  {T*3}", "none", "CM"),
    ("code-fence-open", f"{T*3}\n[x](missing.md)", "none", "CM"),
    ("code-indented", "text\n\n    [x](missing.md)", "none", "CM"),
    ("html-comment", "<!-- [x](missing.md) -->", "none", "CM"),
    ("html-block", "<div>\n[x](missing.md)\n</div>", "none", "CM"),
    ("html-block-open", "<details>\n\n[x](missing.md)\n\n</details>", "broken", "CM"),
    ("html-a", 'text <a href="missing.md">x</a>', "none", "HOUSE"),
    ("html-img", 'text <img src="missing.png">', "none", "HOUSE"),
    ("autolink-path", "<missing.md>", "none", "CM"),
    ("bare-path", "see missing.md", "none", "CM"),
    ("anchor-ok", "[x](plain.md#real-heading)", "ok", "URL"),
    ("anchor-missing", "[x](plain.md#nope)", "ok", "HOUSE"),
    ("anchor-second", "[x](plain.md#twice-1)", "ok", "URL"),
    ("anchor-missing-page", "[x](missing.md#a)", "broken", "URL"),
    ("anchor-self", "# Here\n\n[x](#here)", "ok", "URL"),
    ("anchor-self-missing", "[x](#nope)", "ok", "HOUSE"),
    ("image-ok", "![x](pic.png)", "ok", "CM"),
    ("image-missing", "![x](missing.png)", "broken", "CM"),
    ("image-in-link", "[![i](pic.png)](missing.md)", "broken", "CM"),
    ("brackets-in-text", "[a [b] c](missing.md)", "broken", "CM"),
    ("text-two-lines", "[a\nb](missing.md)", "broken", "CM"),
    ("folder", "[x](sub)", "ok", "HOUSE"),
    ("folder-slash", "[x](sub/)", "ok", "HOUSE"),
    ("folder-empty", "[x](empty/)", "ok", "HOUSE"),
    ("folder-missing", "[x](nodir/)", "broken", "HOUSE"),
    ("file-slash", "[x](plain.md/)", "broken", "HOUSE"),
    ("file-noext", "[x](noext)", "ok", "URL"),
    ("no-md", "[x](plain)", "broken", "URL"),
    ("root-ok", "[x](/plain.md)", "ok", "HOUSE"),
    ("root-missing", "[x](/missing.md)", "broken", "HOUSE"),
    ("outside-ok", "[x](../outside.md)", "ok", "URL"),
    ("outside-missing", "[x](../missing.md)", "broken", "URL"),
    ("http", "[x](https://example.com/missing.md)", "external", "URL"),
    ("mailto", "[x](mailto:a@example.com)", "external", "URL"),
    ("no-scheme-host", "[x](//example.com/a.md)", "external", "URL"),
    ("front-matter", '---\nsee: "[x](missing.md)"\n---\n\n# T', "none", "HOUSE"),
    ("front-matter-after", "---\ntitle: a\n---\n\n[x](missing.md)", "broken", "CM"),
    ("table", "| a |\n|---|\n| [x](missing.md) |", "broken", "CM"),
    ("footnote", "a[^1]\n\n[^1]: [x](missing.md)", "broken", "CM"),
    ("crlf", "# T\r\n\r\n[x](missing.md)\r\n", "broken", "CM"),
    ("wikilink-here", "[[missing]]", "none", "CM"),
    ("backslash", "[x](sub\\page.md)", "broken", "URL"),
    ("not-utf8", b"caf\xe9 [x](missing.md)", "broken", "HOUSE"),
]
WIKILINK = [  # nothing here has an outside standard: HOUSE, close to what Obsidian documents
    ("w-ok", "[[plain]]", "ok"), ("w-missing", "[[missing]]", "broken"), ("w-case", "[[PLAIN]]", "ok"),
    ("w-md", "[[plain.md]]", "ok"), ("w-label", "[[plain|a label]]", "ok"), ("w-label-missing", "[[missing|a label]]", "broken"),
    ("w-anchor", "[[plain#Real heading]]", "ok"), ("w-anchor-missing", "[[plain#nope]]", "ok"), ("w-self", "[[#Here]]", "ok"),
    ("w-space", "[[a b]]", "ok"), ("w-padded", "[[ plain ]]", "ok"), ("w-percent", "[[100%]]", "ok"),
    ("w-path", "[[sub/page]]", "ok"), ("w-name-only", "[[page]]", "ok"), ("w-wrong-folder", "[[nodir/page]]", "broken"),
    ("w-part-path", "[[deep/same]]", "ok"), ("w-ambiguous", "[[same]]", "ok"), ("w-dot", "[[v1.2]]", "ok"),
    ("w-embed", "![[pic.png]]", "ok"), ("w-embed-missing", "![[missing.png]]", "broken"), ("w-folder", "[[sub]]", "broken"),
    ("w-code", f"{T}[[missing]]{T}", "none"), ("w-fence", f"{T*3}\n[[missing]]\n{T*3}", "none"),
    ("w-table", "| a |\n|---|\n| [[plain\\|b]] |", "ok"), ("w-table-missing", "| a |\n|---|\n| [[missing\\|b]] |", "broken"),
    ("w-front-matter", '---\nup: "[[missing]]"\n---\n\n# T', "none"), ("w-empty", "[[]]", "none"),
    ("w-md-link", "[x](plain.md)", "ok"), ("w-md-link-missing", "[x](missing.md)", "broken"), ("w-unicode", "[[uni-é]]", "ok"),
]
NOEXT = [
    ("n-ok", "[x](plain)", "ok"), ("n-missing", "[x](missing)", "broken"), ("n-with-md", "[x](plain.md)", "ok"),
    ("n-path", "[x](sub/page)", "ok"), ("n-anchor", "[x](plain#real-heading)", "ok"), ("n-dot", "[x](v1.2)", "ok"),
    ("n-dot-missing", "[x](v1.3)", "broken"), ("n-space", "[x](a%20b)", "ok"), ("n-image", "![x](pic.png)", "ok"),
    ("n-image-missing", "![x](missing.png)", "broken"), ("n-image-as-page", "![x](plain)", "broken"), ("n-both", "[x](both)", "ok"),
    ("n-folder", "[x](sub/)", "ok"), ("n-page-slash", "[x](plain/)", "broken"), ("n-root", "[x](/plain)", "ok"),
    ("n-case", "[x](case)", "broken"), ("n-code", f"{T}[x](missing){T}", "none"), ("n-ref", "[x][r]\n\n[r]: missing", "broken"),
]


def put(path, text):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as f:
        f.write(text if isinstance(text, bytes) else text.encode())


if __name__ == "__main__":
    out, expected = sys.argv[1], {}
    for style, cases in (("markdown", MARKDOWN), ("wikilink", WIKILINK), ("noext", NOEXT)):
        for name, text in FILES.items():
            put(f"{out}/{style}/{name}", text)
        for name, text, answer, *source in cases:
            put(f"{out}/{style}/{name}.md", text if isinstance(text, bytes) else text + "\n")
            expected[f"{style}/{name}.md"] = [answer, source[0] if source else "HOUSE"]
    put(f"{out}/outside.md", "# Outside the base\n")
    put(f"{out}/expected.json", json.dumps(expected, indent=1))
    print(len(expected), "cases")
