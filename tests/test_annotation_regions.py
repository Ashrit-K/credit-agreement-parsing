"""Recorded PDF coordinates are display context, never annotation identity."""
import json
from pathlib import Path
import re
import pytest

from credit_agreement_extractor.annotation import AnnotationStore, build_annotation_document


def test_pdf_outline_is_unfilled_and_padded_without_changing_source_geometry():
    html = (Path(__file__).parents[1] / 'src/credit_agreement_extractor/annotation.html').read_text()
    outline = re.search(r'\.pdf-highlight::after\{([^}]+)\}', html)
    assert outline is not None, 'Use a display-only outline around the recorded geometry'
    assert 'inset:-8px' in outline[1]
    assert 'border:2px solid #ff0000' in outline[1]
    assert 'background:transparent' in outline[1]
    assert "box.style[key]=(region[key]*100)+'%'" in html


def canonical(origin='BOTTOMLEFT'):
    return {'pages': {'1': {'size': {'width': 600, 'height': 800}},
                      '2': {'size': {'width': 600, 'height': 800}}},
            'texts': [{'self_ref': '#/texts/0', 'text': 'Borrower names.',
                       'prov': [{'page_no': 1, 'bbox': {
                           'l': 60, 'r': 540, 't': 720, 'b': 640, 'coord_origin': origin}}]}]}


def document(data):
    hierarchy = {'source_sha256': 'a'*64, 'reading_order': ['#/texts/0'],
                 'items': {'#/texts/0': {'pages': [1], 'heading_path': [], 'container_path': []}}}
    return build_annotation_document(data, hierarchy, source_sha256='a'*64,
                                     name='agreement.pdf', document_id='011')


def test_bottom_left_normalizes_to_image_top_left():
    region = document(canonical())['preview_regions']['#/texts/0'][0]
    assert region['page'] == 1
    assert [region[k] for k in ['left', 'top', 'width', 'height']] == pytest.approx([.1, .1, .8, .1])


def test_top_left_and_multiple_page_regions_stay_separate():
    data = canonical('TOPLEFT')
    data['texts'][0]['prov'][0]['bbox'].update(t=80, b=160)
    data['texts'][0]['prov'].append({'page_no': 2, 'bbox': {
        'l': 60, 'r': 300, 't': 720, 'b': 640, 'coord_origin': 'BOTTOMLEFT'}})
    regions = document(data)['preview_regions']['#/texts/0']
    assert [r['page'] for r in regions] == [1, 2]
    assert regions[0]['top'] == pytest.approx(.1)
    assert regions[1]['width'] == pytest.approx(.4)


@pytest.mark.parametrize('bad', ['origin', 'outside', 'nan', 'zero', 'missing_page', 'missing_bbox'])
def test_missing_or_invalid_coordinates_have_no_guessed_box(bad):
    data = canonical()
    provenance = data['texts'][0]['prov'][0]
    if bad == 'origin': provenance['bbox']['coord_origin'] = 'UNKNOWN'
    if bad == 'outside': provenance['bbox']['r'] = 900
    if bad == 'nan': provenance['bbox']['l'] = float('nan')
    if bad == 'zero': provenance['bbox']['r'] = provenance['bbox']['l']
    if bad == 'missing_page': data['pages'] = {}
    if bad == 'missing_bbox': provenance.pop('bbox')
    view = document(data)
    assert view['preview_regions']['#/texts/0'] == []
    assert view['preview_warnings']['#/texts/0']


def test_preview_metadata_never_changes_catalog_or_saved_records(tmp_path):
    old = canonical()
    old.pop('pages')
    old['texts'][0].pop('prov')
    before = document(old)
    store = AnnotationStore(tmp_path)
    store.save(before, '#/texts/0', ['parties_and_roles'], revision=0, notes='Keep this note')
    path = store._path(before)
    raw = path.read_bytes()
    after = document(canonical())
    assert before['passages'] == after['passages']
    assert before['catalog_sha256'] == after['catalog_sha256']
    assert store._path(after) == path
    assert store.load(after)['annotations'] == json.loads(raw)['annotations']
    assert path.read_bytes() == raw
