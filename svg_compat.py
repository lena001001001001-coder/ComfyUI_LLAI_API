"""SVG compatibility helpers for saved LLAI media."""

import re


XLINK_NS = 'xmlns:xlink="http://www.w3.org/1999/xlink"'


def make_illustrator_compatible_svg(svg_text):
    """Use legacy xlink hrefs that Illustrator expects for SVG image/use refs."""
    if not isinstance(svg_text, str) or not svg_text:
        return svg_text

    added_xlink = False

    def patch_ref_tag(match):
        nonlocal added_xlink
        tag = match.group(0)
        if "xlink:href" in tag:
            return tag
        href = re.search(r"(?<![:\w-])href\s*=\s*(\"[^\"]*\"|'[^']*')", tag)
        if not href:
            return tag
        added_xlink = True
        return f"{tag[:href.start()]}xlink:href={href.group(1)}{tag[href.end():]}"

    compatible = re.sub(r"<(?:image|use)\b[^>]*>", patch_ref_tag, svg_text, flags=re.IGNORECASE)
    if not added_xlink or "xmlns:xlink" in compatible:
        return compatible

    return re.sub(
        r"<svg\b([^>]*)>",
        lambda match: f"<svg{match.group(1)} {XLINK_NS}>",
        compatible,
        count=1,
        flags=re.IGNORECASE,
    )
