"""Turning a CV selection into a PDF with cv-gen's renderer.

The only place that reads the contact details. The renderer loads nothing named in the text,
local or remote, so profile text can't make it read files or fetch pages.
"""

from collections.abc import Mapping
from typing import Any

from app.cv_profile import Profile, ProfileProblem, is_compact, resolve

NOT_COMPACT = (
    "Not compact: that needs compact_earlier_experience in the profile and an "
    "'Earlier Experience' section in the template"
)


def render_pdf(
    profile: Profile, selection: Mapping[str, Any], style: str | None
) -> tuple[bytes, list[str]]:
    """The CV as a PDF, compact whenever it can be, and cv-gen's layout warnings."""
    # WeasyPrint needs Pango, so it is only imported when a PDF is made.
    from cv_generator.cli import BUNDLED_STYLESHEETS, InputError, render_role_pdf

    role = resolve(profile, selection, with_contact=True)
    stylesheet = BUNDLED_STYLESHEETS.get(style) if style else None
    compact = is_compact(profile, selection)
    try:
        pdf, warnings = render_role_pdf(role, stylesheet, compact=compact)
    except InputError as e:
        raise ProfileProblem(str(e)) from e
    if not compact:
        warnings = [NOT_COMPACT, *warnings]
    return pdf, warnings
