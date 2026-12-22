"""Run with python -B .github/test_activity.py, without network access."""
from datetime import date, timedelta
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
import activity


def calendar(end):
    for offset in range(365):
        day = end - timedelta(days=offset)
        count = {0: "78 contributions", 1: "1 contribution"}.get(offset, "No contributions")
        yield f'<td data-date="{day}" id="d{offset}"></td>'
        yield f'<tool-tip for="d{offset}">{count} on {day}</tool-tip>'


today = date(2027, 1, 1)
html = "".join(calendar(today))
data = activity.summarize(html, today)
assert data == (date(2026, 2, 1), today, [0] * 10 + [1, 78], 2)
for view in activity.VIEWS:
    svg = activity.render(data, view)
    assert b": 79 " in svg and b">78</text>" in svg
    assert svg.count(b'stroke-width="1.6"') == 10
    assert (b"2 dias ativos" in svg) == view.startswith("pt")
    assert (b"618 390" in svg) == view.endswith("mobile")

for invalid in ("", html.replace('for="d1"', 'for="missing"'), "".join(calendar(today - timedelta(days=2)))):
    try:
        activity.summarize(invalid, today)
    except ValueError:
        continue
    raise AssertionError("Incomplete or stale calendar accepted")
