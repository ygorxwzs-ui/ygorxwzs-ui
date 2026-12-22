"""Draw the calendar visible to an anonymous visitor, including the current month."""

from datetime import date, datetime, timedelta, timezone
from html.parser import HTMLParser
from http.client import HTTPException
from http.server import BaseHTTPRequestHandler
from pathlib import Path
import re
from urllib.parse import urlsplit, parse_qs
from urllib.request import Request, urlopen

URL = "https://github.com/users/ygorxwzs-ui/contributions"
ASSETS = Path(__file__).resolve().parents[1] / "assets"
VIEWS = ("en", "pt", "en-mobile", "pt-mobile")


class Calendar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.cells = {}
        self.tooltip = None
        self.days = {}

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag == "td" and "data-date" in attrs:
            self.cells[attrs["id"]] = date.fromisoformat(attrs["data-date"])
        if tag == "tool-tip":
            self.tooltip = self.cells.get(attrs.get("for"))

    def handle_endtag(self, tag):
        if tag == "tool-tip":
            self.tooltip = None

    def handle_data(self, data):
        if self.tooltip is None or not data.strip():
            return
        match = re.match(r"(No|\d[\d,]*) contributions? on ", data.strip())
        if not match or self.tooltip in self.days:
            raise ValueError(f"Unexpected GitHub tooltip for {self.tooltip}")
        count = match[1].replace(",", "")
        self.days[self.tooltip] = 0 if count == "No" else int(count)


def summarize(html, today):
    calendar = Calendar()
    calendar.feed(html)
    calendar.close()
    end = max(calendar.cells.values())
    if not today - timedelta(days=1) <= end <= today:
        raise ValueError(f"Unexpected calendar date: {end}")
    start = date(end.year if end.month == 12 else end.year - 1, end.month % 12 + 1, 1)
    months = [0] * 12
    active = 0
    for i in range((end - start).days + 1):
        day = start + timedelta(days=i)
        if day not in calendar.days:
            raise ValueError(f"Missing GitHub data for {day}")
        count = calendar.days[day]
        months[(day.month - start.month) % 12] += count
        active += count > 0
    return start, end, months, active


def chart(start, end, months, active, pt, mobile):
    names = ("jan fev mar abr mai jun jul ago set out nov dez" if pt else
             "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec").split()
    labels = names[start.month - 1:] + names[:start.month - 1]
    first = f"1 {labels[0]}" if pt else f"{labels[0]} 1"
    if start.year != end.year:
        first += f" {start.year}" if pt else f", {start.year}"
    period = (f"{first} – {end.day} {labels[-1]} {end.year}" if pt else
              f"{first} – {labels[-1]} {end.day}, {end.year}")
    total = sum(months)
    unit = ("contribuição" if total == 1 else "contribuições") if pt else (
        "contribution" if total == 1 else "contributions")
    days = ("dia ativo" if active == 1 else "dias ativos") if pt else (
        "active day" if active == 1 else "active days")
    w, h, x0, base = (618, 390, 34, 335) if mobile else (1000, 270, 380, 193)
    caption = f"{period}: {total} {unit}, {active} {days}"
    values = ", ".join(f"{m} {n}" for m, n in zip(labels, months))
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" font-family="Arial, sans-serif" fill="#191819">',
        f'<title>{caption}</title><desc>{values}</desc>',
        '<rect width="100%" height="100%" fill="#f2f0e9"/>',
    ]
    if mobile:
        svg += [
            f'<text x="24" y="38" font-size="24">{period}</text>',
            f'<text x="21" y="115" font-size="72" font-weight="bold" letter-spacing="-4">{total}<tspan fill="#d60a34">.</tspan></text>',
            f'<text x="330" y="81" font-size="26">{unit}</text>',
            f'<text x="330" y="115" font-size="26">{active} {days}</text>',
            '<path d="M24 139H594" stroke="#c2bdbb"/>',
        ]
    else:
        svg += [
            f'<text x="32" y="50" font-size="21">{period}</text>',
            f'<text x="27" y="153" font-size="{min(106, 440 // len(str(total)))}" font-weight="bold" letter-spacing="-5">{total}<tspan fill="#d60a34">.</tspan></text>',
            f'<text x="32" y="199" font-size="24">{unit}</text>',
            f'<text x="32" y="231" font-size="24">{active} {days}</text>',
            '<path d="M330 24V246" stroke="#c2bdbb"/>',
        ]
    peak = max(months)
    for i, (label, n) in enumerate(zip(labels, months)):
        height = max(5, round(143 * n / max(11, peak)))
        top = base - height if n else base - 7
        svg.append(f'<g transform="translate({x0 + i * 50} {base})" text-anchor="middle" font-size="{24 if mobile else 19}">')
        svg.append(f'<text y="41">{label}</text>')
        if n:
            svg += [
                f'<path fill="#910220" d="M-19 -7l11 7v-{height}l-11 -7Z"/>',
                f'<path fill="#df062e" d="M-8 0h27v-{height}H-8Z"/>',
                f'<text y="{-height - 14}" font-size="{min(22, 72 // len(str(n)))}" font-weight="bold">{n}</text>',
            ]
            for y in range(13, height - 3, 13):
                svg.append(f'<path d="M-19 {-y - 7}l11 7h27" fill="none" stroke="#f2f0e9" stroke-width="1.6"/>')
        color = "#ff5967" if n else "#cecac6"
        svg.append(f'<path fill="{color}" d="M-19 {top - base - 7}h27l11 7h-27Z"/></g>')
    return "\n".join(svg + ["</svg>", ""])


def load_calendar():
    request = Request(URL, headers={"Accept-Language": "en-US"})
    with urlopen(request, timeout=8) as response:
        return summarize(response.read().decode("utf-8"), datetime.now(timezone.utc).date())


def render(data, view):
    return chart(*data, pt=view.startswith("pt"), mobile=view.endswith("-mobile")).encode()


# A warm instance can recover a newer calendar than the bundled snapshot.
last_good = None


class handler(BaseHTTPRequestHandler):
    def do_GET(self):
        global last_good
        views = parse_qs(urlsplit(self.path).query).get("view")
        if not views or len(views) != 1 or views[0] not in VIEWS:
            self.send_error(404)
            return
        view = views[0]
        try:
            data = load_calendar()
        except (OSError, HTTPException, ValueError, KeyError) as error:
            print(f"Calendar unavailable: {error}")
            source = "memory" if last_good else "snapshot"
            body = (render(last_good, view) if last_good else
                    (ASSETS / f"activity-{view}.svg").read_bytes())
        else:
            last_good = data
            source = "calendar"
            body = render(data, view)

        ttl = 1800 if source == "calendar" else 60
        self.send_response(200)
        self.send_header("Content-Type", "image/svg+xml; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "public, max-age=300" if source == "calendar" else "public, max-age=60")
        self.send_header("Vercel-CDN-Cache-Control", f"public, s-maxage={ttl}, stale-while-revalidate=60")
        self.send_header("X-Chart-Source", source)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    do_HEAD = do_GET


if __name__ == "__main__":
    data = load_calendar()
    start, end, months, active = data
    print(f"{start} to {end}: {sum(months)} contributions on {active} days. Monthly: {months}")
    for view in VIEWS:
        (ASSETS / f"activity-{view}.svg").write_bytes(render(data, view))
