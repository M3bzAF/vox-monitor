"""Extract the already-observed VOX calendar/showtime structure from raw HTML.

Uses only Python's standard library, with no browser, JavaScript, or third-party
parser. Returns the same snapshot model used by the monitor's existing logic.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Iterator

VOID_TAGS = {
    "area", "base", "br", "col", "embed", "hr", "img", "input",
    "link", "meta", "param", "source", "track", "wbr",
}


@dataclass(eq=False)
class Node:
    tag: str
    attrs: dict[str, str]
    parent: Node | None = None
    contents: list[Node | str] = field(default_factory=list)

    def children(self) -> Iterator[Node]:
        return (item for item in self.contents if isinstance(item, Node))

    def descendants(self, tag: str | None = None) -> Iterator[Node]:
        # Iterative walk retains document order, including nested lists.
        stack = list(reversed(list(self.children())))
        while stack:
            item = stack.pop()
            if tag is None or item.tag == tag:
                yield item
            stack.extend(reversed(list(item.children())))

    def has_class(self, cls: str) -> bool:
        return cls in self.attrs.get("class", "").split()

    def ancestors(self) -> Iterator[Node]:
        item = self.parent
        while item is not None:
            yield item
            item = item.parent

    def text(self) -> str:
        parts: list[str] = []
        stack = list(reversed(self.contents))
        while stack:
            item = stack.pop()
            if isinstance(item, str):
                parts.append(item)
            elif item.tag not in {"script", "style"}:
                stack.extend(reversed(item.contents))
        return " ".join("".join(parts).split())

    def following_siblings(self) -> Iterator[Node]:
        if self.parent is None:
            return
        found = False
        for item in self.parent.children():
            if found:
                yield item
            elif item is self:
                found = True


class TreeParser(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.root = Node("#document", {})
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        parent = self.stack[-1]
        item = Node(tag, {k: v or "" for k, v in attrs}, parent)
        parent.contents.append(item)
        if tag not in VOID_TAGS:
            self.stack.append(item)

    def handle_startendtag(self, tag, attrs):
        # XHTML-style self-closing markup.
        self.handle_starttag(tag, attrs)
        if tag not in VOID_TAGS:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        for i in range(len(self.stack) - 1, 0, -1):
            if self.stack[i].tag == tag:
                del self.stack[i:]
                break

    def handle_data(self, data):
        self.stack[-1].contents.append(data)


def first(iterable):
    return next(iter(iterable), None)


def extract_snapshot(html: str, movie_slug: str) -> dict:
    parser = TreeParser()
    parser.feed(html)
    parser.close()
    root = parser.root

    # Exact public page structure observed: div.scroll > div.viewport > ol.
    # A calendar entry is a direct LI with either a date anchor or a selected SPAN.
    calendars = []
    for viewport in root.descendants("div"):
        if not viewport.has_class("viewport") or not any(
            a.tag == "div" and a.has_class("scroll") for a in viewport.ancestors()
        ):
            continue
        for ol in viewport.children():
            if ol.tag != "ol":
                continue
            rows = []
            for li in ol.children():
                if li.tag != "li":
                    continue
                anchor = first(a for a in li.descendants("a") if a.attrs.get("href"))
                span = first(li.descendants("span"))
                rows.append({
                    "href": anchor.attrs["href"] if anchor is not None else None,
                    "selected": span.text() if anchor is None and span is not None else None,
                })
            calendars.append(rows)

    # Only read live booking anchors inside the targeted film article.
    movies = [n for n in root.descendants("article")
              if n.has_class("movie-compare") and n.attrs.get("data-slug") == movie_slug]
    shows = []
    for movie in movies:
        for heading in movie.descendants("h3"):
            cinema = heading.text()
            # Stop at the next cinema heading; no cross-cinema attribution.
            for sibling in heading.following_siblings():
                if sibling.tag == "h3":
                    break
                # Showtimes are in the lists adjacent to the relevant heading.
                for anchor in sibling.descendants("a"):
                    if not anchor.has_class("showtime") or not anchor.attrs.get("href"):
                        continue
                    shows.append({
                        "cinema": cinema,
                        "time": anchor.text(),
                        "href": anchor.attrs["href"],
                        "disabled": anchor.has_class("unavailable") or anchor.has_class("disabled")
                                    or anchor.attrs.get("aria-disabled", "").casefold() == "true",
                    })

    title = first(root.descendants("title"))
    return {
        "calendars": calendars,
        "shows": shows,
        "movieFound": bool(movies),
        "hasHeader": any("view times and book" in n.text().casefold() for n in root.descendants("h1")),
        "title": title.text() if title is not None else "",
    }
