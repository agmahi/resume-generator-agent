from agents.shared.resume_parser import Role
from agents.shared.resume_render import (
    _group_experience_by_company,
    _markdown_to_html,
    _contact_to_html,
)


def _role(company: str, title: str = "Role") -> Role:
    return Role(company=company, title=title, location="L", start="S", end="E", bullets=[])


# --- _group_experience_by_company ---

def test_group_empty_list():
    assert _group_experience_by_company([]) == []


def test_group_single_role():
    r = _role("Acme")
    grouped = _group_experience_by_company([r])
    assert grouped == [("Acme", [r])]


def test_group_adjacent_same_company():
    r1 = _role("Acme", "Senior")
    r2 = _role("Acme", "Junior")
    grouped = _group_experience_by_company([r1, r2])
    assert grouped == [("Acme", [r1, r2])]


def test_group_non_adjacent_same_company_kept_separate():
    r1 = _role("Acme")
    r2 = _role("Beta")
    r3 = _role("Acme")
    grouped = _group_experience_by_company([r1, r2, r3])
    assert grouped == [("Acme", [r1]), ("Beta", [r2]), ("Acme", [r3])]


# --- _markdown_to_html ---

def test_md_empty_string():
    assert _markdown_to_html("") == ""


def test_md_bullets_only():
    out = _markdown_to_html("- one\n- two")
    assert out == "<ul>\n<li>one</li>\n<li>two</li>\n</ul>"


def test_md_paragraph_only():
    assert _markdown_to_html("hello") == "<div>hello</div>"


def test_md_mixed_bullet_then_para_reopens_list():
    out = _markdown_to_html("- bullet1\nparagraph\n- bullet2")
    # ul opens, closes when paragraph hits, reopens for second bullet.
    assert out == "<ul>\n<li>bullet1</li>\n</ul>\n<div>paragraph</div>\n<ul>\n<li>bullet2</li>\n</ul>"


def test_md_bold_inside_bullet():
    assert _markdown_to_html("- **Languages:** Python") == "<ul>\n<li><strong>Languages:</strong> Python</li>\n</ul>"


def test_md_escapes_ampersand_and_angles():
    out = _markdown_to_html("- R&D and C++ <T> generics")
    assert "&amp;" in out
    assert "&lt;T&gt;" in out
    # The literal <strong> from bold-regex never fires here (no **), so no real <strong> tags.
    assert "<strong>" not in out


def test_md_escape_then_bold_substitution():
    out = _markdown_to_html("- **R&D**")
    # & inside the bold span gets escaped, then <strong> wraps the escaped content.
    assert "<strong>R&amp;D</strong>" in out


def test_md_skips_blank_lines():
    out = _markdown_to_html("- one\n\n- two")
    assert out == "<ul>\n<li>one</li>\n<li>two</li>\n</ul>"


# --- _contact_to_html ---

def test_contact_email_only():
    out = _contact_to_html("user@example.com")
    assert '<a href="mailto:user@example.com">user@example.com</a>' in out


def test_contact_phone_only():
    out = _contact_to_html("(555) 123-4567")
    assert 'class="phone"' in out
    assert "(555) 123-4567" in out


def test_contact_three_segments_separated_by_dot():
    out = _contact_to_html("Bay Area, CA · (555) 123-4567 · user@example.com")
    assert "<div>Bay Area, CA</div>" in out
    assert 'class="phone"' in out
    assert 'href="mailto:user@example.com"' in out


def test_contact_pipe_separator():
    out = _contact_to_html("NYC | (555) 123-4567 | user@example.com")
    assert "<div>NYC</div>" in out
    assert 'class="phone"' in out


def test_contact_short_digit_string_is_not_phone():
    out = _contact_to_html("NYC 10")
    # Only 2 digits — not enough for the .phone heuristic.
    assert 'class="phone"' not in out
    assert "<div>NYC 10</div>" in out


def test_contact_escapes_special_chars():
    out = _contact_to_html("R&D Bay")
    assert "<div>R&amp;D Bay</div>" in out


def test_contact_no_separator_single_segment():
    out = _contact_to_html("just-a-string")
    assert "<div>just-a-string</div>" in out
