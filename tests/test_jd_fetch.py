import httpx
import pytest
import respx

from agents.shared.jd_fetch import fetch_jd_text, JDFetchError


def test_reads_local_file_as_utf8(tmp_path):
    f = tmp_path / "jd.md"
    f.write_text("# Job\nWe are hiring an engineer.\n", encoding="utf-8")
    text = fetch_jd_text(str(f))
    assert "We are hiring" in text


def test_local_file_missing_raises():
    with pytest.raises(JDFetchError, match="not found"):
        fetch_jd_text("/no/such/file.md")


@respx.mock
def test_fetches_url_and_strips_html():
    respx.get("https://example.com/job").mock(
        return_value=httpx.Response(
            200,
            html=(
                "<html><body><nav>nav</nav><main><h1>Senior Engineer</h1>"
                "<p>You will build things.</p></main><script>alert(1)</script></body></html>"
            ),
        )
    )
    text = fetch_jd_text("https://example.com/job")
    assert "Senior Engineer" in text
    assert "You will build things" in text
    # Script tags are stripped.
    assert "alert" not in text


@respx.mock
def test_url_timeout_raises_clean_error():
    respx.get("https://slow.example.com/job").mock(side_effect=httpx.ConnectTimeout("timeout"))
    with pytest.raises(JDFetchError, match="couldn't fetch"):
        fetch_jd_text("https://slow.example.com/job")


@respx.mock
def test_url_http_error_raises_clean_error():
    respx.get("https://example.com/missing").mock(return_value=httpx.Response(404))
    with pytest.raises(JDFetchError, match="404"):
        fetch_jd_text("https://example.com/missing")
