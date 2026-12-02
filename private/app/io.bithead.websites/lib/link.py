#
# Websites — root-relative URLs in HTML and CSS.
#
# A value that starts with / is prefixed with /s/<short-name>. A value that
# already starts with /s/, a scheme, a protocol-relative URL, and a relative
# URL stay as written. A script body and a .js file are not read.
#

import re

from .exception import ValidationError


_SCRIPT = re.compile(
    r"(?P<open><script\b[^>]*>)(?P<body>.*?)(?P<close></script>)",
    re.IGNORECASE | re.DOTALL
)
_STYLE = re.compile(
    r"(?P<open><style\b[^>]*>)(?P<body>.*?)(?P<close></style>)",
    re.IGNORECASE | re.DOTALL
)
_ATTR = re.compile(
    r"(?P<name>href|srcset|src|action|poster)"
    r"(?P<eq>\s*=\s*)"
    r"(?P<q>['\"])"
    r"(?P<val>.*?)"
    r"(?P=q)",
    re.IGNORECASE | re.DOTALL
)
_STYLE_ATTR = re.compile(
    r"(?P<name>style)"
    r"(?P<eq>\s*=\s*)"
    r"(?P<q>['\"])"
    r"(?P<val>.*?)"
    r"(?P=q)",
    re.IGNORECASE | re.DOTALL
)
_IMPORT = re.compile(
    r"(@import\s+)(?P<q>['\"])(?P<val>.*?)(?P=q)",
    re.IGNORECASE | re.DOTALL
)
_CSS_URL = re.compile(
    r"(url\(\s*)(?P<q>['\"]?)(?P<val>[^)'\"]*)(?P=q)(\s*\))",
    re.IGNORECASE
)


def rewrite_root_relative(text: str, short_name: str, kind: str) -> str:
    """Prefix a root-relative URL with /s/<short-name>.

    kind is html or css. A value that already starts with /s/ is left as
    written, as is a scheme, a protocol-relative URL, and a relative URL.
    """
    if kind == "css":
        return _rewrite_css(text, short_name)
    if kind == "html":
        return _rewrite_html(text, short_name)
    raise ValidationError("The file could not be rewritten.")


def _rewrite_html(text: str, short_name: str) -> str:
    text, scripts = _hold(_SCRIPT, text, "S", _rewrite_script, short_name)
    text, styles = _hold(_STYLE, text, "C", _rewrite_style, short_name)
    text = _rewrite_markup(text, short_name)
    text = _restore(text, "C", styles)
    return _restore(text, "S", scripts)


def _rewrite_script(match, short_name: str) -> str:
    return (
        _rewrite_markup(match.group("open"), short_name)
        + match.group("body")
        + match.group("close")
    )


def _rewrite_style(match, short_name: str) -> str:
    return (
        _rewrite_markup(match.group("open"), short_name)
        + _rewrite_css(match.group("body"), short_name)
        + match.group("close")
    )


def _hold(pattern, text, token, rewrite, short_name: str):
    held = []

    def replace(match):
        held.append(rewrite(match, short_name))
        return f"\u0000{token}{len(held) - 1}\u0000"

    return pattern.sub(replace, text), held


def _restore(text: str, token: str, held: list) -> str:
    for index, block in enumerate(held):
        text = text.replace(f"\u0000{token}{index}\u0000", block)
    return text


def _rewrite_markup(text: str, short_name: str) -> str:
    def style_attr(match):
        value = _rewrite_css(match.group("val"), short_name)
        return _quoted(match, value)

    def attr(match):
        name = match.group("name").lower()
        value = match.group("val")
        if name == "srcset":
            value = _rewrite_srcset(value, short_name)
        else:
            value = _prefix(value, short_name)
        return _quoted(match, value)

    text = _STYLE_ATTR.sub(style_attr, text)
    return _ATTR.sub(attr, text)


def _quoted(match, value: str) -> str:
    return (
        match.group("name")
        + match.group("eq")
        + match.group("q")
        + value
        + match.group("q")
    )


def _rewrite_srcset(value: str, short_name: str) -> str:
    parts = []
    for piece in value.split(","):
        item = piece.strip()
        if item == "":
            continue
        bits = item.split()
        bits[0] = _prefix(bits[0], short_name)
        parts.append(" ".join(bits))
    return ", ".join(parts)


def _rewrite_css(text: str, short_name: str) -> str:
    def imported(match):
        value = _prefix(match.group("val"), short_name)
        return match.group(1) + match.group("q") + value + match.group("q")

    def url(match):
        value = _prefix(match.group("val").strip(), short_name)
        quote = match.group("q")
        return match.group(1) + quote + value + quote + match.group(4)

    text = _IMPORT.sub(imported, text)
    return _CSS_URL.sub(url, text)


def _prefix(value: str, short_name: str) -> str:
    if value.startswith("/s/"):
        return value
    if value.startswith("/") and not value.startswith("//"):
        return f"/s/{short_name}{value}"
    return value
