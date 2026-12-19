from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_templates_have_no_inline_event_handlers_or_cdn_chart():
    html = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    lowered = html.lower()
    assert "onclick=" not in lowered
    assert "onkeyup=" not in lowered
    assert "onchange=" not in lowered
    assert "oninput=" not in lowered
    assert "cdn.jsdelivr.net" not in lowered
    assert "/static/js/vendor/chart.umd.min.js" in html
    assert 'role="dialog"' in html
    assert 'aria-modal="true"' in html


def test_vendored_chartjs_exists_and_matches_sri_shape():
    chart = ROOT / "static" / "js" / "vendor" / "chart.umd.min.js"
    assert chart.exists()
    assert chart.stat().st_size > 100_000
    html = (ROOT / "templates" / "index.html").read_text(encoding="utf-8")
    assert "sha384-" in html


def test_frontend_js_avoids_unsafe_inline_escaping_helpers_and_uses_text_content():
    js = (ROOT / "static" / "js" / "app.js").read_text(encoding="utf-8")
    assert "escapeJs" not in js
    assert "data-action" in js
    # Insights/recommendations must be rendered via safe DOM methods
    assert "appendBoldMarkdown" in js
    assert "RecEl.innerHTML = ''" in js or "recEl.innerHTML = ''" in js
    # CSV cells are sanitized against formula injection
    assert "sanitizeCsvCell" in js
    # Copy actions catch clipboard failures
    assert "navigator.clipboard.writeText" in js
    assert ".catch(" in js
