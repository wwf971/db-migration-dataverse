"""Pictures drawn in an Excel sheet as its own shapes (doc/dmt_impl_export_file.md#pictures): boxes with
words in them, and lines through points, grouped as one picture a person moves, resizes and copies in
Excel, crisp at any zoom. No image library is needed: the shapes are DrawingML written into the workbook
openpyxl saved (it writes images and charts, not shapes).

    picture   { width, height, itemList }   in px, its top left at 0, 0; the items in the order drawn
      box     { type: 'box', x, y, width, height, shape?: rect | roundRect | ellipse, radius?, fill?, line?,
                lineWidth?, isDashed?, align?: l | ctr, paragraphList?: [[{ text, size?, isBold?, color? }]] }
              radius: of the corners of a roundRect in px (8), whatever its size
              fill, line: a color (RRGGBB) or none; a paragraph is a list of runs; size in px
      line    { type: 'line', pointList: [[x, y], ...], color?, width?, isDashed?, isArrow? }

    picture_check(picture) -> picture       what an export is given checked: kinds, numbers, sizes
    drawing_add(data, sheet_name, anchor_list, font) -> data
              the bytes of a workbook with pictures in one of its sheets: anchor_list [{ row, column,
              picture, name }] (row and column counted from 0: the cell the top left of a picture stands
              in); font: the typeface of their words
    PX_PER_ROW                              how high a row of the default height is in px (20)

A px is 9525 EMU, the unit of DrawingML; a size in px is 3/4 of a point.
"""
from __future__ import annotations

import io
import re
import zipfile
from typing import List
from xml.sax.saxutils import escape

from dmt.core.error import invalid

EMU_PER_PX = 9525
PX_PER_ROW = 20
PICTURE_ITEM_MAX = 40000
PICTURE_SIZE_MAX = 200000
COLOR = re.compile(r'[0-9A-Fa-f]{6}')
SHAPE_LIST = ('rect', 'roundRect', 'ellipse')
NS_R = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'
REL_DRAWING = 'http://schemas.openxmlformats.org/officeDocument/2006/relationships/drawing'
TYPE_DRAWING = 'application/vnd.openxmlformats-officedocument.drawing+xml'
DASH = '<a:prstDash val="dash"/>'
ARROW = '<a:tailEnd type="triangle" w="sm" len="sm"/>'


def _number(value, what: str, least: float = -PICTURE_SIZE_MAX, most: float = PICTURE_SIZE_MAX) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not (least <= value <= most):
        raise invalid(f'a picture has {what} between {least} and {most}: {value!r}')
    return float(value)


def _color(value, what: str):
    if value in (None, 'none'):
        return None
    if not isinstance(value, str) or not COLOR.fullmatch(value):
        raise invalid(f'a color of a picture is six hex digits or none ({what}): {value!r}')
    return value.upper()


def picture_check(picture) -> dict:
    """a picture as the app sends it, checked; numbers rounded to tenths of a px"""
    if not isinstance(picture, dict) or not isinstance(picture.get('itemList'), list):
        raise invalid('a picture is { width, height, itemList }')
    if len(picture['itemList']) > PICTURE_ITEM_MAX:
        raise invalid(f'a picture holds {PICTURE_ITEM_MAX} items at most')
    out = {'width': _number(picture.get('width'), 'a width', 1), 'height': _number(picture.get('height'), 'a height', 1), 'itemList': []}
    for item in picture['itemList']:
        if not isinstance(item, dict) or item.get('type') not in ('box', 'line'):
            raise invalid('an item of a picture is a box or a line')
        if item['type'] == 'box':
            shape = item.get('shape') or 'rect'
            if shape not in SHAPE_LIST:
                raise invalid(f'a box of a picture is one of {list(SHAPE_LIST)}')
            paragraph_list = []
            for paragraph in item.get('paragraphList') or []:
                if not isinstance(paragraph, list):
                    raise invalid('a paragraph of a box is a list of runs')
                paragraph_list.append([{'text': str(run.get('text') or '')[:400], 'size': _number(run.get('size', 11), 'a size of words', 4, 72),
                                        'isBold': bool(run.get('isBold')), 'color': _color(run.get('color'), 'words')} for run in paragraph if isinstance(run, dict)])
            out['itemList'].append({'type': 'box', 'shape': shape, **{key: _number(item.get(key), key, 0 if key in ('width', 'height') else -PICTURE_SIZE_MAX) for key in ('x', 'y', 'width', 'height')},
                                    'radius': _number(item.get('radius', 8), 'a radius', 0, 1000), 'fill': _color(item.get('fill'), 'a fill'), 'line': _color(item.get('line'), 'a border'), 'lineWidth': _number(item.get('lineWidth', 1), 'a border width', 0, 20),
                                    'isDashed': bool(item.get('isDashed')), 'align': 'ctr' if item.get('align') == 'ctr' else 'l', 'paragraphList': paragraph_list})
        else:
            point_list = item.get('pointList')
            if not isinstance(point_list, list) or len(point_list) < 2:
                raise invalid('a line of a picture goes through two points at least')
            out['itemList'].append({'type': 'line', 'pointList': [[_number(point[0], 'a point'), _number(point[1], 'a point')] for point in point_list if isinstance(point, list) and len(point) == 2],
                                    'color': _color(item.get('color', '94A3B8'), 'a line') or '94A3B8', 'width': _number(item.get('width', 1.25), 'a line width', 0.25, 20),
                                    'isDashed': bool(item.get('isDashed')), 'isArrow': bool(item.get('isArrow'))})
    return out


# ---------- DrawingML

def _emu(px: float) -> int:
    return int(round(px * EMU_PER_PX))


def _fill(color) -> str:
    return f'<a:solidFill><a:srgbClr val="{color}"/></a:solidFill>' if color else '<a:noFill/>'


def _run(run: dict, font: str) -> str:
    size = int(round(run['size'] * 75))  # px to hundredths of a point
    typeface = escape(font, {'"': '&quot;'})
    return (f'<a:r><a:rPr lang="ja-JP" altLang="en-US" sz="{size}" b="{1 if run["isBold"] else 0}" dirty="0">{_fill(run["color"] or "1F2937")}'
            f'<a:latin typeface="{typeface}"/><a:ea typeface="{typeface}"/><a:cs typeface="{typeface}"/></a:rPr><a:t>{escape(run["text"])}</a:t></a:r>')


def _box(item: dict, shape_id: int, font: str) -> str:
    # the radius of a corner is a part of the shorter side in DrawingML (100000: all of it): a radius in px kept whatever the size
    adjust = ''
    if item['shape'] == 'roundRect':
        part = int(round(min(50000, item['radius'] / max(1.0, min(item['width'], item['height'])) * 100000)))
        adjust = f'<a:gd name="adj" fmla="val {part}"/>'
    geometry = f'<a:prstGeom prst="{item["shape"]}"><a:avLst>{adjust}</a:avLst></a:prstGeom>'
    line = (f'<a:ln w="{_emu(item["lineWidth"])}">{_fill(item["line"])}{DASH if item["isDashed"] else ""}</a:ln>'
            if item['line'] else '<a:ln><a:noFill/></a:ln>')
    # words at the left keep a little room from the border; centred ones none, so a mark stands in the middle of a small box
    inset_left, inset_right = (0, 0) if item['align'] == 'ctr' else (_emu(6), _emu(4))
    paragraph_xml = ''.join(f'<a:p><a:pPr algn="{item["align"]}"/>{"".join(_run(run, font) for run in paragraph)}</a:p>' for paragraph in item['paragraphList']) or '<a:p><a:endParaRPr lang="en-US"/></a:p>'
    return (f'<xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="{shape_id}" name="Box {shape_id}"/><xdr:cNvSpPr/></xdr:nvSpPr>'
            f'<xdr:spPr><a:xfrm><a:off x="{_emu(item["x"])}" y="{_emu(item["y"])}"/><a:ext cx="{max(1, _emu(item["width"]))}" cy="{max(1, _emu(item["height"]))}"/></a:xfrm>'
            f'{geometry}{_fill(item["fill"])}{line}</xdr:spPr>'
            f'<xdr:txBody><a:bodyPr wrap="none" lIns="{inset_left}" tIns="0" rIns="{inset_right}" bIns="0" anchor="ctr" rtlCol="0"><a:noAutofit/></a:bodyPr><a:lstStyle/>{paragraph_xml}</xdr:txBody></xdr:sp>')


def _line(item: dict, shape_id: int) -> str:
    xs = [point[0] for point in item['pointList']]
    ys = [point[1] for point in item['pointList']]
    left, top = min(xs), min(ys)
    width, height = max(1, _emu(max(xs) - left)), max(1, _emu(max(ys) - top))
    point_xml = ''.join(f'<a:{"moveTo" if index == 0 else "lnTo"}><a:pt x="{_emu(point[0] - left)}" y="{_emu(point[1] - top)}"/></a:{"moveTo" if index == 0 else "lnTo"}>'
                        for index, point in enumerate(item['pointList']))
    return (f'<xdr:sp macro="" textlink=""><xdr:nvSpPr><xdr:cNvPr id="{shape_id}" name="Line {shape_id}"/><xdr:cNvSpPr/></xdr:nvSpPr>'
            f'<xdr:spPr><a:xfrm><a:off x="{_emu(left)}" y="{_emu(top)}"/><a:ext cx="{width}" cy="{height}"/></a:xfrm>'
            f'<a:custGeom><a:avLst/><a:gdLst/><a:ahLst/><a:cxnLst/><a:rect l="0" t="0" r="r" b="b"/><a:pathLst><a:path w="{width}" h="{height}" fill="none">{point_xml}</a:path></a:pathLst></a:custGeom>'
            f'<a:noFill/><a:ln w="{_emu(item["width"])}" cap="rnd">{_fill(item["color"])}{DASH if item["isDashed"] else ""}<a:round/>'
            f'{ARROW if item["isArrow"] else ""}</a:ln></xdr:spPr></xdr:sp>')


def _anchor(anchor: dict, first_id: int, font: str) -> tuple:
    picture = anchor['picture']
    width, height = _emu(picture['width']), _emu(picture['height'])
    shape_id = first_id
    child_list = []
    for item in picture['itemList']:
        shape_id += 1
        child_list.append(_box(item, shape_id, font) if item['type'] == 'box' else _line(item, shape_id))
    name = escape(str(anchor.get('name') or 'Picture'), {'"': '&quot;'})
    xml = (f'<xdr:oneCellAnchor><xdr:from><xdr:col>{anchor["column"]}</xdr:col><xdr:colOff>0</xdr:colOff><xdr:row>{anchor["row"]}</xdr:row><xdr:rowOff>0</xdr:rowOff></xdr:from>'
           f'<xdr:ext cx="{width}" cy="{height}"/>'
           f'<xdr:grpSp><xdr:nvGrpSpPr><xdr:cNvPr id="{first_id}" name="{name}"/><xdr:cNvGrpSpPr/></xdr:nvGrpSpPr>'
           f'<xdr:grpSpPr><a:xfrm><a:off x="0" y="0"/><a:ext cx="{width}" cy="{height}"/><a:chOff x="0" y="0"/><a:chExt cx="{width}" cy="{height}"/></a:xfrm></xdr:grpSpPr>'
           f'{"".join(child_list)}</xdr:grpSp><xdr:clientData/></xdr:oneCellAnchor>')
    return xml, shape_id + 1


def drawing_xml(anchor_list: List[dict], font: str) -> str:
    body = []
    next_id = 2
    for anchor in anchor_list:
        xml, next_id = _anchor(anchor, next_id, font)
        body.append(xml)
    return ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
            '<xdr:wsDr xmlns:xdr="http://schemas.openxmlformats.org/drawingml/2006/spreadsheetDrawing" xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main">'
            + ''.join(body) + '</xdr:wsDr>')


# ---------- into the workbook

def _sheet_part_of(files: dict, sheet_name: str) -> str:
    """the part of the sheet of that name: xl/worksheets/sheetN.xml, read off the workbook and its rels"""
    book = files['xl/workbook.xml'].decode('utf-8')
    rels = files['xl/_rels/workbook.xml.rels'].decode('utf-8')
    for match in re.finditer(r'<sheet\b[^>]*>', book):
        tag = match.group(0)
        name = re.search(r'name="([^"]*)"', tag).group(1)
        if name == escape(sheet_name, {'"': '&quot;'}):
            rid = re.search(r'r:id="([^"]*)"', tag) or re.search(r'\bid="([^"]*)"', tag)
            for rel in re.finditer(r'<Relationship\b[^>]*>', rels):
                if f'Id="{rid.group(1)}"' in rel.group(0):
                    target = re.search(r'Target="([^"]*)"', rel.group(0)).group(1)
                    return target.lstrip('/') if target.startswith('/') else 'xl/' + target
    raise invalid(f'the workbook has no sheet {sheet_name}')


def drawing_add(data: bytes, sheet_name: str, anchor_list: List[dict], font: str) -> bytes:
    """the bytes of a workbook with the pictures drawn in one of its sheets"""
    if not anchor_list:
        return data
    with zipfile.ZipFile(io.BytesIO(data)) as source:
        files = {info.filename: source.read(info.filename) for info in source.infolist()}
        order = [info.filename for info in source.infolist()]
    sheet_part = _sheet_part_of(files, sheet_name)
    number = 1
    while f'xl/drawings/drawing{number}.xml' in files:
        number += 1
    drawing_part = f'xl/drawings/drawing{number}.xml'
    files[drawing_part] = drawing_xml(anchor_list, font).encode('utf-8')
    order.append(drawing_part)
    # the sheet names its drawing: a relationship of its own, and an element in its place
    folder, file = sheet_part.rsplit('/', 1)
    rels_part = f'{folder}/_rels/{file}.rels'
    rid = 'rIdDmtDrawing1'
    relationship = f'<Relationship Id="{rid}" Type="{REL_DRAWING}" Target="../drawings/drawing{number}.xml"/>'
    if rels_part in files:
        files[rels_part] = files[rels_part].decode('utf-8').replace('</Relationships>', relationship + '</Relationships>').encode('utf-8')
    else:
        files[rels_part] = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                            f'<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">{relationship}</Relationships>').encode('utf-8')
        order.append(rels_part)
    sheet = files[sheet_part].decode('utf-8')
    root = re.search(r'<worksheet\b[^>]*>', sheet).group(0)
    if 'xmlns:r=' not in root:
        sheet = sheet.replace(root, root[:-1] + f' xmlns:r="{NS_R}">', 1)
    # after the page setup and the breaks, before a legacy drawing (of comments) and the tables, as the schema orders them
    element = f'<drawing r:id="{rid}"/>'
    place = min([index for index in (sheet.find(tag) for tag in ('<legacyDrawing', '<legacyDrawingHF', '<drawingHF', '<picture', '<oleObjects', '<controls',
                                                                 '<webPublishItems', '<tableParts', '<extLst', '</worksheet>')) if index >= 0])
    files[sheet_part] = (sheet[:place] + element + sheet[place:]).encode('utf-8')
    types = files['[Content_Types].xml'].decode('utf-8')
    files['[Content_Types].xml'] = types.replace('</Types>', f'<Override PartName="/{drawing_part}" ContentType="{TYPE_DRAWING}"/></Types>').encode('utf-8')
    out = io.BytesIO()
    with zipfile.ZipFile(out, 'w', zipfile.ZIP_DEFLATED) as target:
        for name in order:
            target.writestr(name, files[name])
    return out.getvalue()
