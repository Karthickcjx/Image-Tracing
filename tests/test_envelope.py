"""Check that the synthetic charts preserve disconnected series."""
from xml.etree import ElementTree as ET

from tools.envelope import plot


def test_plot_gaps_and_order() -> None:
    rows = [dict(name="A & B", severity=s, max_mm=.04, mean_mm=.01, p95_mm=.03)
            for s in (0., .2, .6)]
    rows.append(dict(name="A & B", severity=.4, failure="invalid"))
    svg = plot(rows, .035)
    assert svg == plot(rows[::-1], .035)
    root = ET.fromstring(svg)
    assert len(root.findall("{*}circle")) == 9
    assert len(root.findall("{*}line")) == 3
    assert "A & B" in "".join(root.itertext())


def test_plot_all_rejected() -> None:
    rows = [dict(name="ring", severity=0., failure="invalid")]
    root = ET.fromstring(plot(rows, .035))
    assert not root.findall("{*}circle")
