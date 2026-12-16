"""Read-only PDF preview geometry, deliberately separate from label identity.

Docling records boxes in PDF page units. The browser needs fractions of its
rendered image, measured from the top left. No text search, new extraction or
human decisions participate in this transformation.
"""
from __future__ import annotations

import math


def _number(value):
    """Accept finite recorded numbers, not strings, booleans or NaN."""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ValueError('Non-finite or non-numeric coordinate.')
    return float(value)


def _region(provenance, pages):
    page = provenance['page_no']
    if type(page) is not int or page < 1:
        raise ValueError('Invalid page number.')
    size = pages[str(page)]['size']
    width, height = _number(size['width']), _number(size['height'])
    if width <= 0 or height <= 0:
        raise ValueError('Invalid page size.')
    box = provenance['bbox']
    left, right = _number(box['l']), _number(box['r'])
    y1, y2 = _number(box['t']), _number(box['b'])
    origin = box['coord_origin']
    if origin == 'BOTTOMLEFT':
        top, bottom = height-max(y1, y2), height-min(y1, y2)
    elif origin == 'TOPLEFT':
        top, bottom = min(y1, y2), max(y1, y2)
    else:
        raise ValueError('Unknown coordinate origin.')
    # Tolerate floating-point roundoff only. A genuinely out-of-page or empty
    # box is not silently clipped into a plausible-looking source highlight.
    epsilon = 1e-6
    if (right <= left or bottom <= top or left < -epsilon or top < -epsilon
            or right > width+epsilon or bottom > height+epsilon):
        raise ValueError('Empty or out-of-page box.')
    left, right = max(0, left), min(width, right)
    top, bottom = max(0, top), min(height, bottom)
    return {'page': page, 'left': left/width, 'top': top/height,
            'width': (right-left)/width, 'height': (bottom-top)/height}


def build_preview_regions(canonical, item_ids):
    """Return valid recorded regions and visible warnings per review item.

    This metadata is appended outside the existing hashed passage list. A
    preview improvement must never change which file holds someone's labels.
    Multiple recorded regions stay separate, including those on different
    pages. Bad preview metadata cannot prevent a person reviewing the text.
    """
    index = {item['self_ref']: item
             for collection in ('texts', 'tables', 'pictures', 'form_items', 'key_value_items')
             for item in canonical.get(collection, [])}
    regions_by_item, warnings_by_item = {}, {}
    pages = canonical.get('pages', {})
    for item_id in item_ids:
        regions, warnings = [], []
        provenance = index.get(item_id, {}).get('prov', [])
        if not isinstance(provenance, list):
            provenance = []
        for entry in provenance:
            try:
                region = _region(entry, pages)
            except (KeyError, TypeError, ValueError, OverflowError):
                warnings.append('A recorded region has unavailable or invalid PDF coordinates.')
                continue
            if region not in regions:
                regions.append(region)
        if not regions:
            warnings.append('No usable PDF bounding box was recorded for this passage.')
        regions_by_item[item_id] = regions
        warnings_by_item[item_id] = list(dict.fromkeys(warnings))
    return regions_by_item, warnings_by_item
