"""Render the guides in docs/ into site/docs/<slug>.html.

The markdown in docs/ stays the only source. GitHub renders it as is, and this script turns
the same files into web pages that share the look of site/index.html.

    uv run --no-project --with markdown==3.11.4 python scripts/build_site.py

The output is deterministic: the same docs give byte-identical pages (no dates, no random
ids). Broken links between docs, links to files that do not exist and #anchors that do not
exist stop the build with an error.
"""

from __future__ import annotations

import html
import posixpath
import re
import sys
import xml.etree.ElementTree as etree
from dataclasses import dataclass
from pathlib import Path

import markdown
from markdown.extensions import Extension
from markdown.inlinepatterns import InlineProcessor
from markdown.treeprocessors import Treeprocessor
from markdown.util import AtomicString

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "site" / "docs"
REPO = "https://github.com/Harshil-Jani/oss-dlp"
SITE = "https://harshil-jani.github.io/oss-dlp"
BRANCH = "main"


@dataclass(frozen=True)
class Page:
    slug: str
    src: str  # path from the repo root
    nav: str
    description: str


# Order of the left nav and of the prev/next links.
PAGES = [
    Page("start", "docs/START.md", "Start here",
         "Set up OSS-DLP for your company's Slack and Telegram on your own server, step by step, "
         "in 30 to 60 minutes."),
    Page("deploy", "docs/DEPLOY.md", "Install on a server",
         "Run OSS-DLP on a Linux server with Docker Compose: keys, tokens, HTTPS for the "
         "dashboard, backups, upgrades and monitoring."),
    Page("slack", "docs/connectors/slack.md", "Connect Slack",
         "Connect OSS-DLP to Slack: create the app from a manifest, get the tokens, choose "
         "channel modes, and see what happens on a match."),
    Page("telegram", "docs/connectors/telegram.md", "Connect Telegram",
         "Connect OSS-DLP to Telegram groups: create the bot, make it an admin with Delete "
         "messages, and configure alerts."),
    Page("admin", "docs/ADMIN.md", "Use the dashboard",
         "The OSS-DLP admin dashboard: findings, audit log, vault, access log, connectors, "
         "settings and security defaults."),
    Page("detection", "docs/DETECTION.md", "What it detects",
         "Exactly what OSS-DLP detects: cloud keys, private keys, database passwords, Aadhaar, "
         "PAN and card numbers, with the checks behind each."),
    Page("troubleshooting", "docs/TROUBLESHOOTING.md", "Troubleshooting",
         "Fixes for common OSS-DLP problems: the bot not seeing a channel, Telegram admin "
         "rights, token errors and dashboard access."),
    Page("demo", "docs/DEMO.md", "Try the demo",
         "Try the OSS-DLP dashboard with fake data in one command, no Slack or Telegram tokens "
         "needed."),
]
SRC_TO_SLUG = {p.src: p.slug for p in PAGES}
SLUG_TO_NAV = {p.slug: p.nav for p in PAGES}


def gh_slug(value: str, separator: str = "-") -> str:
    """Heading ids the way GitHub makes them, so #anchors work on both."""
    value = value.strip().lower()
    value = re.sub(r"[^\w\- ]", "", value)
    return value.replace(" ", "-")


class LinkError(Exception):
    pass


# --- markdown extensions --------------------------------------------------------------

# Bare URLs, as GitHub links them. Code spans are handled earlier and are not touched.
URL_RE = r"(?<![\w/\"'<(=])(https?://[^\s<>()\[\]`]*[^\s<>()\[\]`.,;:!?'\"*])"


class BareUrl(InlineProcessor):
    def handleMatch(self, m, data):  # noqa: N802 (markdown API)
        el = etree.Element("a")
        el.set("href", m.group(1))
        el.text = AtomicString(m.group(1))
        return el, m.start(0), m.end(0)


class SiteTree(Treeprocessor):
    """Rewrite links, wrap tables, turn "[ ]" list items into checkboxes."""

    def __init__(self, md, page: Page, links: list):
        super().__init__(md)
        self.page = page
        self.links = links

    def run(self, root):
        parents = {c: p for p in root.iter() for c in p}
        for el in list(root.iter()):
            if el.tag == "a" and el.get("href") and "headerlink" not in (el.get("class") or ""):
                href = self.rewrite(el.get("href"))
                el.set("href", href)
                # "[DEPLOY.md](../DEPLOY.md)" reads as a file name on the site: use the page name.
                slug = href.split(".html")[0] if ".html" in href and "://" not in href else None
                if slug in SLUG_TO_NAV and len(el) == 0 and (el.text or "").endswith(".md"):
                    el.text = SLUG_TO_NAV[slug]
            elif el.tag == "table":
                head = el.find("thead")
                if head is not None and not "".join(head.itertext()).strip():
                    el.remove(head)  # "| | |" header: a two-column list with no labels
                first = el.find("thead/tr")
                if first is None:
                    first = el.find("tbody/tr")
                cols = len(first) if first is not None else 0
                longest = max(len("".join(tr.itertext()).strip()) for tr in el.iter("tr"))
                # Many columns and long rows: keep a readable width and scroll on phones.
                wide = cols >= 3 and longest >= 70
                labels = ["".join(th.itertext()).strip() for th in el.findall("thead/tr/th")]
                if labels:
                    # Phones show wide tables as stacked cards; each cell names its column.
                    for tr in el.findall("tbody/tr"):
                        for j, td in enumerate(tr):
                            if j < len(labels) and labels[j]:
                                td.set("data-label", labels[j])
                wrap = etree.Element("div", {"class": "table-wrap" + (" wide" if wide else "")})
                parent = parents[el]
                i = list(parent).index(el)
                parent.remove(el)
                wrap.append(el)
                parent.insert(i, wrap)
            elif el.tag == "li":
                holder = el
                if (not (el.text or "").strip()) and len(el) and el[0].tag == "p":
                    holder = el[0]
                text = holder.text or ""
                if text.startswith("[ ] ") or text.startswith("[x] "):
                    box = etree.Element("input", {"type": "checkbox", "disabled": "disabled"})
                    if text.startswith("[x]"):
                        box.set("checked", "checked")
                    box.tail = " " + text[4:]
                    holder.text = ""
                    holder.insert(0, box)
                    el.set("class", "task")

    def rewrite(self, href: str) -> str:
        if re.match(r"^[a-z]+:", href) or href.startswith("//"):
            return href
        path, _, frag = href.partition("#")
        if not path:
            self.links.append((self.page.slug, self.page.slug, frag, href))
            return href
        target = posixpath.normpath(posixpath.join(posixpath.dirname(self.page.src), path))
        if target.startswith(".."):
            raise LinkError(f"{self.page.src}: link leaves the repo: {href}")
        suffix = f"#{frag}" if frag else ""
        if target in SRC_TO_SLUG:
            slug = SRC_TO_SLUG[target]
            self.links.append((self.page.slug, slug, frag, href))
            return f"{slug}.html{suffix}"
        full = ROOT / target
        if not full.exists():
            raise LinkError(f"{self.page.src}: link to a missing file: {href}")
        kind = "tree" if full.is_dir() else "blob"
        return f"{REPO}/{kind}/{BRANCH}/{target}{suffix}"


class SiteExtension(Extension):
    def __init__(self, page: Page, links: list):
        super().__init__()
        self.page = page
        self.links = links

    def extendMarkdown(self, md):  # noqa: N802 (markdown API)
        md.inlinePatterns.register(BareUrl(URL_RE, md), "bare_url", 5)
        md.treeprocessors.register(SiteTree(md, self.page, self.links), "site_tree", 1)


# --- rendering ------------------------------------------------------------------------

def render(page: Page, links: list) -> tuple[str, str, set[str], str]:
    """Return (title, body html, heading ids, "on this page" rail html) for one page."""
    text = (ROOT / page.src).read_text(encoding="utf-8")
    m = re.search(r"^# (.+)$", text, re.M)
    if not m:
        raise SystemExit(f"{page.src}: no '# Title' line")
    title = m.group(1).strip()
    md = markdown.Markdown(
        extensions=[
            "tables",
            "fenced_code",
            "sane_lists",
            "toc",
            SiteExtension(page, links),
        ],
        extension_configs={
            "toc": {
                "slugify": gh_slug,
                "permalink": "#",
                "permalink_class": "headerlink",
                "permalink_title": "Link to this section",
                "toc_depth": "2-4",
            }
        },
        output_format="html",
    )
    body = md.convert(text)
    ids = set(re.findall(r'\sid="([^"]+)"', body))
    sections = h2_entries(md.toc_tokens)
    # The page title needs no "link to this section" mark.
    body = re.sub(r'(<h1 [^>]*>.*?)<a class="headerlink"[^>]*>#</a>(</h1>)', r"\1\2", body, count=1)
    body = keep_short_code_together(body)
    # Copy button on every code block. The click handler is in the page script.
    body = body.replace(
        "<pre><code",
        '<div class="codebox"><button class="copy" type="button" '
        'aria-live="polite">Copy</button><pre><code',
    ).replace("</code></pre>", "</code></pre></div>")
    rail = ""
    if len(sections) >= 2:
        items = "\n".join(f'<li><a href="#{i}">{n}</a></li>' for i, n in sections)
        rail = (f'<aside class="toc" aria-label="On this page">\n<div class="label">On this page'
                f'</div>\n<ul>\n{items}\n</ul>\n</aside>')
        otp = (f'<details class="otp">\n<summary>On this page ({len(sections)} sections)</summary>'
               f'\n<ul>\n{items}\n</ul>\n</details>')
        # Below 1200px the list sits after the first paragraph under the title.
        m = re.search(r"</h1>\s*<p>.*?</p>", body, re.S)
        if m is None:
            m = re.search(r"</h1>", body)
        body = body[: m.end()] + "\n" + otp + body[m.end():]
    return title, body, ids, rail


def h2_entries(tokens: list) -> list[tuple[str, str]]:
    """(id, escaped name) for every h2, from markdown's toc tokens, in page order."""
    out = []
    for t in tokens:
        if t["level"] == 2:
            out.append((t["id"], html.escape(html.unescape(t["name"]))))
        out.extend(h2_entries(t.get("children", [])))
    return out


def keep_short_code_together(body: str) -> str:
    """Stop browsers breaking short inline code after a hyphen ("--no-" / "open").

    Each short word with a hyphen goes in a nowrap span. The text itself is unchanged, so
    copying it gives exactly what is written. Code blocks (<pre>) are left alone.
    """

    def fix_code(m: re.Match) -> str:
        inner = m.group(1)
        if "<" in inner:
            return m.group(0)
        words = re.split(r"( +)", inner)
        out = [
            f'<span class="nw">{w}</span>' if "-" in w and len(w) <= 28 and w.strip() else w
            for w in words
        ]
        return "<code>" + "".join(out) + "</code>"

    parts = re.split(r"(<pre>.*?</pre>)", body, flags=re.S)
    return "".join(
        part if part.startswith("<pre>") else re.sub(r"<code>(.*?)</code>", fix_code, part)
        for part in parts
    )


def nav_html(current: str) -> str:
    items = []
    for p in PAGES:
        cur = ' aria-current="page"' if p.slug == current else ""
        items.append(f'<li><a href="{p.slug}.html"{cur}>{html.escape(p.nav)}</a></li>')
    return "<ul>\n" + "\n".join(items) + "\n</ul>"


def page_html(page: Page, title: str, body: str, rail: str = "") -> str:
    i = PAGES.index(page)
    prev_p = PAGES[i - 1] if i > 0 else None
    next_p = PAGES[i + 1] if i + 1 < len(PAGES) else None
    pn = []
    if prev_p:
        pn.append(f'<a class="prev" href="{prev_p.slug}.html"><span>Previous</span>'
                  f'{html.escape(prev_p.nav)}</a>')
    else:
        pn.append('<span></span>')
    if next_p:
        pn.append(f'<a class="next" href="{next_p.slug}.html"><span>Next</span>'
                  f'{html.escape(next_p.nav)}</a>')
    nav = nav_html(page.slug)
    return TEMPLATE.format(
        title=html.escape(f"{title} | OSS-DLP docs"),
        description=html.escape(page.description),
        canonical=f"{SITE}/docs/{page.slug}.html",
        nav=nav,
        current=html.escape(page.nav),
        body=body,
        rail=rail,
        prevnext="\n".join(pn),
        edit=f"{REPO}/edit/{BRANCH}/{page.src}",
        source=f"{REPO}/blob/{BRANCH}/{page.src}",
    )


TEMPLATE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<meta name="description" content="{description}">
<link rel="canonical" href="{canonical}">
<link rel="icon" href="../assets/brand/favicon.svg" type="image/svg+xml">
<link rel="icon" href="../assets/brand/favicon-32.png" type="image/png" sizes="32x32">
<link rel="apple-touch-icon" href="../assets/brand/icon-512.png">
<meta property="og:type" content="article">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{canonical}">
<meta property="og:image" content="https://harshil-jani.github.io/oss-dlp/assets/brand/social-card.png">
<meta name="twitter:card" content="summary_large_image">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Roboto:ital,wght@0,300;0,400;0,500;0,700;0,900;1,400&family=Roboto+Mono:wght@400;500&display=swap" rel="stylesheet">
<style>
  :root {{
    --ink: #1f2933;
    --muted: #52606d;
    --line: #d9dee3;
    --bg: #ffffff;
    --soft: #f5f7f8;
    --accent: #1f2933;
  }}
  * {{ box-sizing: border-box; }}
  html {{ -webkit-text-size-adjust: 100%; scroll-padding-top: 16px; }}
  body {{
    margin: 0;
    font-family: 'Roboto', sans-serif;
    font-size: 17px;
    line-height: 1.6;
    color: var(--ink);
    background: var(--bg);
  }}
  a {{ color: var(--ink); }}
  .wrap {{ max-width: 1160px; margin: 0 auto; padding: 0 20px; }}
  header.top {{ border-bottom: 1px solid var(--line); }}
  header.top .wrap {{ display: flex; align-items: center; justify-content: space-between; height: 60px; }}
  .logo {{ font-weight: 900; font-size: 18px; letter-spacing: 0.2px; color: var(--ink); text-decoration: none; }}
  header nav a {{ display: inline-flex; align-items: center; min-height: 44px; color: var(--muted); text-decoration: none; margin-left: 20px; font-size: 15px; }}
  header nav a:hover, header nav a[aria-current] {{ color: var(--ink); }}
  .layout {{ display: grid; grid-template-columns: 220px minmax(0, 1fr); gap: 56px; padding-top: 40px; padding-bottom: 64px; }}
  .layout > * {{ min-width: 0; }}
  .side {{ position: sticky; top: 24px; align-self: start; }}
  .side .label, .mnav summary {{ font-size: 13px; font-weight: 500; color: var(--muted); text-transform: uppercase; letter-spacing: 0.6px; }}
  .side ul, .mnav ul {{ list-style: none; padding: 0; margin: 10px 0 0; }}
  .side li a, .mnav li a {{ display: block; padding: 7px 12px; margin-left: -12px; border-radius: 6px; color: var(--muted); text-decoration: none; font-size: 15px; }}
  .side li a:hover, .mnav li a:hover {{ color: var(--ink); background: var(--soft); }}
  .side li a[aria-current], .mnav li a[aria-current] {{ color: var(--ink); background: var(--soft); font-weight: 500; }}
  .mnav {{ display: none; }}
  article {{ max-width: 760px; min-width: 0; }}
  article > p, article > ul, article > ol, article > blockquote {{ max-width: 68ch; }}
  h1 {{ font-size: 40px; line-height: 1.15; font-weight: 900; margin: 0 0 20px; }}
  h2 {{ font-size: 26px; line-height: 1.25; font-weight: 700; margin: 44px 0 12px; padding-top: 20px; border-top: 1px solid var(--line); }}
  h3 {{ font-size: 19px; line-height: 1.3; font-weight: 700; margin: 30px 0 8px; }}
  h4 {{ font-size: 17px; font-weight: 700; margin: 24px 0 6px; }}
  .headerlink {{ margin-left: 8px; color: var(--muted); text-decoration: none; font-weight: 400; opacity: 0; }}
  h2:hover .headerlink, h3:hover .headerlink, h4:hover .headerlink, .headerlink:focus {{ opacity: 1; }}
  p {{ margin: 0 0 14px; }}
  ul, ol {{ padding-left: 24px; margin: 0 0 14px; }}
  li {{ margin-bottom: 6px; }}
  li > ul, li > ol {{ margin: 6px 0 0; }}
  li.task {{ list-style: none; position: relative; margin-left: -24px; padding-left: 28px; }}
  li.task input {{ position: absolute; left: 0; top: 5px; margin: 0; width: 16px; height: 16px; accent-color: var(--ink); }}
  strong {{ font-weight: 700; }}
  code, pre {{ font-family: 'Roboto Mono', ui-monospace, monospace; font-size: 14px; }}
  code {{ background: var(--soft); padding: 1px 5px; border-radius: 4px; overflow-wrap: anywhere; }}
  pre {{
    background: var(--soft); border: 1px solid var(--line); border-radius: 6px;
    padding: 14px 16px; overflow-x: auto; margin: 0; white-space: pre; line-height: 1.55;
  }}
  .nw {{ white-space: nowrap; }}
  pre code {{ background: none; padding: 0; overflow-wrap: normal; }}
  /* The Copy button is a tab above the block, so it never covers code. */
  .codebox {{ margin: 16px 0; display: flex; flex-direction: column; }}
  .copy {{
    position: static; align-self: flex-end; margin: 0 0 -1px; min-height: 32px; padding: 0 12px;
    font-family: 'Roboto', sans-serif; font-size: 13px; font-weight: 500;
    border: 1px solid var(--line); border-bottom: 0; border-radius: 6px 6px 0 0;
    background: var(--soft); color: var(--ink); cursor: pointer;
  }}
  .copy:hover {{ border-color: var(--ink); border-bottom: 0; }}
  .codebox pre {{
    padding-right: 16px; border-top-right-radius: 0;
    /* Edge shadows that show only when a long line scrolls. */
    background:
      linear-gradient(to right, #f5f7f8 30%, rgba(245,247,248,0)) 0 0,
      linear-gradient(to left, #f5f7f8 30%, rgba(245,247,248,0)) 100% 0,
      radial-gradient(farthest-side at 0 50%, rgba(31,41,51,.16), rgba(31,41,51,0)) 0 0,
      radial-gradient(farthest-side at 100% 50%, rgba(31,41,51,.16), rgba(31,41,51,0)) 100% 0,
      #f5f7f8;
    background-repeat: no-repeat;
    background-size: 40px 100%, 40px 100%, 14px 100%, 14px 100%, auto;
    background-attachment: local, local, scroll, scroll, scroll;
  }}
  /* On this page: right rail on wide screens, a fold-out list under the title otherwise. */
  .toc {{ font-size: 14px; }}
  .toc .label {{ font-size: 12px; font-weight: 500; color: var(--muted); text-transform: uppercase; letter-spacing: 0.6px; margin-bottom: 8px; }}
  .toc ul, .otp ul {{ list-style: none; padding: 0; margin: 0; }}
  .toc li, .otp li {{ margin: 0; }}
  .toc a {{ display: block; padding: 4px 0 4px 12px; border-left: 1px solid var(--line); color: var(--muted); text-decoration: none; }}
  .toc a:hover {{ color: var(--ink); border-left-color: var(--ink); }}
  .otp {{ display: none; }}
  @media (min-width: 1200px) {{
    .wrap.layout {{ max-width: 1320px; grid-template-columns: 220px minmax(0, 760px) 200px; gap: 48px; }}
    .toc {{ position: sticky; top: 24px; align-self: start; max-height: calc(100vh - 48px); overflow: auto; }}
  }}
  @media (max-width: 1199px) {{
    .toc {{ display: none; }}
    .otp {{ display: block; max-width: 68ch; border: 1px solid var(--line); border-radius: 6px; margin: 0 0 24px; }}
    .otp summary {{ min-height: 44px; display: flex; align-items: center; padding: 0 16px; font-size: 14px; font-weight: 500; cursor: pointer; }}
    .otp ul {{ padding: 0 16px 12px; }}
    .otp a {{ display: block; padding: 10px 0; color: var(--ink); text-decoration: none; font-size: 15px; }}
  }}
  .table-wrap {{
    overflow-x: auto; margin: 16px 0 20px; -webkit-overflow-scrolling: touch;
    /* Edge shadows that show only when there is more table to scroll to. */
    background:
      linear-gradient(to right, #fff 30%, rgba(255,255,255,0)) 0 0,
      linear-gradient(to left, #fff 30%, rgba(255,255,255,0)) 100% 0,
      radial-gradient(farthest-side at 0 50%, rgba(31,41,51,.16), rgba(31,41,51,0)) 0 0,
      radial-gradient(farthest-side at 100% 50%, rgba(31,41,51,.16), rgba(31,41,51,0)) 100% 0;
    background-repeat: no-repeat;
    background-size: 40px 100%, 40px 100%, 14px 100%, 14px 100%;
    background-attachment: local, local, scroll, scroll;
  }}
  td code {{ overflow-wrap: break-word; }}
  table {{ width: 100%; border-collapse: collapse; font-size: 15px; }}
  th, td {{ text-align: left; padding: 9px 12px; border-bottom: 1px solid var(--line); vertical-align: top; }}
  th {{ font-weight: 500; color: var(--muted); font-size: 14px; border-bottom-color: var(--ink); }}
  th:first-child, td:first-child {{ padding-left: 0; }}
  blockquote {{ margin: 16px 0; padding: 10px 16px; border-left: 4px solid var(--ink); background: var(--soft); border-radius: 4px; }}
  blockquote p:last-child {{ margin: 0; }}
  .pagefoot {{ max-width: 760px; margin-top: 48px; padding-top: 20px; border-top: 1px solid var(--line); }}
  .prevnext {{ display: grid; grid-template-columns: 1fr 1fr; gap: 16px; }}
  .prevnext a {{ display: block; border: 1px solid var(--line); border-radius: 8px; padding: 12px 16px; text-decoration: none; font-weight: 500; }}
  .prevnext a:hover {{ border-color: var(--ink); }}
  .prevnext a span {{ display: block; font-size: 13px; font-weight: 400; color: var(--muted); }}
  .prevnext .next {{ text-align: right; grid-column: 2; }}
  .edit {{ margin-top: 20px; font-size: 14px; color: var(--muted); }}
  .edit a {{ color: var(--muted); }}
  footer {{ padding: 32px 0 48px; color: var(--muted); font-size: 14px; border-top: 1px solid var(--line); }}
  footer a {{ color: var(--muted); }}
  @media (max-width: 900px) {{
    .layout {{ grid-template-columns: minmax(0, 1fr); gap: 0; padding-top: 0; }}
    .side {{ display: none; }}
    .mnav {{ display: block; border-bottom: 1px solid var(--line); margin: 0 -20px 28px; padding: 0 20px; }}
    .mnav summary {{ cursor: pointer; padding: 14px 0; min-height: 44px; list-style: none; display: flex; justify-content: space-between; align-items: center; }}
    .mnav summary::-webkit-details-marker {{ display: none; }}
    .mnav summary::after {{ content: "+"; font-size: 20px; font-weight: 400; color: var(--ink); }}
    .mnav[open] summary::after {{ content: "\\2212"; }}
    .mnav summary b {{ color: var(--ink); font-weight: 500; text-transform: none; letter-spacing: 0; font-size: 15px; margin-left: 6px; }}
    .mnav ul {{ margin: 0 0 12px; }}
    .mnav li a {{ margin-left: 0; padding: 11px 12px; }}
  }}
  @media (max-width: 640px) {{
    body {{ font-size: 16px; }}
    h1 {{ font-size: 30px; }}
    h2 {{ font-size: 22px; margin-top: 36px; }}
    nav a.hide-sm {{ display: none; }}
    .copy {{ min-height: 44px; min-width: 72px; }}
    th, td {{ padding: 9px 8px; font-size: 14px; }}
    /* Wide tables become stacked cards; each cell shows its column name. */
    .table-wrap.wide {{ background: none; overflow: visible; }}
    .table-wrap.wide thead {{ position: absolute; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap; }}
    .table-wrap.wide tr, .table-wrap.wide td {{ display: block; }}
    .table-wrap.wide tr {{ padding: 12px 0; border-bottom: 1px solid var(--line); }}
    .table-wrap.wide td {{ border: 0; padding: 4px 0; font-size: 15px; }}
    .table-wrap.wide td::before {{ content: attr(data-label); display: block; font-size: 12px; font-weight: 500; color: var(--muted); text-transform: uppercase; letter-spacing: 0.6px; margin-bottom: 2px; }}
    .table-wrap.wide td:first-child {{ font-weight: 700; }}
    .table-wrap.wide td:first-child::before {{ display: none; }}
    .prevnext {{ grid-template-columns: 1fr; }}
    .prevnext .next {{ grid-column: 1; }}
  }}
</style>
</head>
<body>

<header class="top">
  <div class="wrap">
    <a class="logo" href="../">OSS-DLP</a>
    <nav>
      <a class="hide-sm" href="../#how">How it works</a>
      <a class="hide-sm" href="../#self-host">Self-host</a>
      <a href="start.html" aria-current="page">Docs</a>
      <a href="https://github.com/Harshil-Jani/oss-dlp">GitHub</a>
    </nav>
  </div>
</header>

<div class="wrap layout">
  <aside class="side" aria-label="Docs">
    <div class="label">Docs</div>
    <nav>
{nav}
    </nav>
  </aside>
  <main>
    <details class="mnav">
      <summary><span>Docs<b>{current}</b></span></summary>
      <nav aria-label="Docs">
{nav}
      </nav>
    </details>
    <article>
{body}
    </article>
    <div class="pagefoot">
      <nav class="prevnext" aria-label="Previous and next page">
{prevnext}
      </nav>
      <p class="edit"><a href="{edit}">Edit this page on GitHub</a> &middot; <a href="{source}">View the markdown</a></p>
    </div>
  </main>
{rail}
</div>

<footer>
  <div class="wrap">
    <a href="https://github.com/Harshil-Jani/oss-dlp">github.com/Harshil-Jani/oss-dlp</a> &middot; AGPL-3.0
  </div>
</footer>

<script>
  document.querySelectorAll('.codebox .copy').forEach(function (b) {{
    b.addEventListener('click', function () {{
      var pre = b.parentNode.querySelector('pre');
      var text = pre.innerText.replace(/\\n$/, '');
      var done = function (label) {{
        b.textContent = label;
        setTimeout(function () {{ b.textContent = 'Copy'; }}, 2500);
      }};
      var fail = function () {{
        var r = document.createRange();
        r.selectNodeContents(pre);
        var sel = window.getSelection();
        sel.removeAllRanges();
        sel.addRange(r);
        done('Press Ctrl+C');
      }};
      if (!navigator.clipboard) {{ fail(); return; }}
      navigator.clipboard.writeText(text).then(function () {{ done('Copied'); }}).catch(fail);
    }});
  }});
</script>
</body>
</html>
"""


def main() -> int:
    links: list[tuple[str, str, str, str]] = []
    rendered = {}
    ids = {}
    try:
        for page in PAGES:
            title, body, page_ids, rail = render(page, links)
            rendered[page.slug] = (page, title, body, rail)
            ids[page.slug] = page_ids
    except LinkError as e:
        print(f"error: {e}", file=sys.stderr)
        return 1

    bad = [
        f"{src}.html: #{frag} does not exist in {dst}.html (link {href})"
        for src, dst, frag, href in links
        if frag and frag not in ids[dst]
    ]
    for page in PAGES:
        body = rendered[page.slug][2]
        if (
            "```" in body
            or "|---" in body
            or re.search(r"(?<!<pre>)<code>[a-z]*\n", body)  # a fence inside a list item
            or re.search(r'href="(?![a-z]+:)[^"]*\.md(#|")', body)
            or re.search(r"<a [^>]*>[^<]*<a ", body)
        ):
            bad.append(f"{page.src}: markdown left unrendered (fence, table, .md link or nested link)")
    if bad:
        print("error:\n  " + "\n  ".join(bad), file=sys.stderr)
        return 1

    OUT.mkdir(parents=True, exist_ok=True)
    keep = {f"{p.slug}.html" for p in PAGES}
    for old in OUT.glob("*.html"):
        if old.name not in keep:
            old.unlink()
    for slug, (page, title, body, rail) in rendered.items():
        (OUT / f"{slug}.html").write_text(page_html(page, title, body, rail), encoding="utf-8",
                                          newline="\n")
    print(f"wrote {len(rendered)} pages to {OUT.relative_to(ROOT)}/")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
