"""A workbook of very many rows, written as its parts (doc/dmt_impl_export_file.md#a-workbook-of-very-many-rows):
the XML of each sheet written row by row into a zip, every text an inline string, so a result of 150 000
rows and more is a file in seconds. openpyxl (dmt/util/excel.py, excel_sheet.py), which writes every other
workbook of the tool, keeps a cell an object and takes minutes and gigabytes for as many: it stays the
writer of whatever is not that large.

    FastWorkbook(language)             its font by its language (font_of of dmt/util/excel.py)
      .add_sheet(name, widths, freeze_row)   a FastSheet: the widths of its columns, the rows above freeze_row frozen
      .to_bytes()                      the file
    FastSheet.append_row(cells, height?)     cells: (value, style); a number is a number, anything else a text
      .add_merge(ref) · .add_hyperlink(cell, location) · .set_autofilter(ref)

The styles are the S_… below, declared once in _styles_xml: the look of the sheets the migration check
writes side by side (dmt/check/check_excel_export.py; rust-check/src/excel_export.rs writes the same
with rust_xlsxwriter). The words and their widths are the export's (word_of, text_width of dmt/util/excel.py).
"""
from __future__ import annotations

import io
import zipfile
from typing import Any, List, Optional, Tuple
from xml.sax.saxutils import escape

from dmt.util.excel import font_of

# what a value of an attribute needs beside what escape() does
_ATTRIBUTE = {'"': '&quot;'}

# Style indices matching _styles_xml()
S_NONE = 0
S_TITLE = 1
S_META = 2
S_HEAD_OUTCOME = 3
S_HEAD_LEFT = 4
S_HEAD_RIGHT = 5
S_COL_HEAD = 6
S_NORM = 7
S_DIM = 8
S_DIFFER = 9
S_WARN = 10
S_EMPTY = 11
S_LINK = 12
S_OUT_DIFFERENT = 13
S_OUT_MISSING = 14
S_OUT_AMBIGUOUS = 15
S_OUT_FAILED = 16
S_OUT_SAME = 17
S_NUM = 18

_INVALID_XML_CTRL = dict.fromkeys(list(range(0x00, 0x09)) + [0x0B, 0x0C] + list(range(0x0E, 0x20)))


def _col_letter(idx_1based: int) -> str:
    out = []
    n = idx_1based
    while n > 0:
        n, r = divmod(n - 1, 26)
        out.append(chr(65 + r))
    return ''.join(reversed(out))


def _xml_text(s: str) -> str:
    cleaned = s.translate(_INVALID_XML_CTRL)
    if len(cleaned) > 32000:
        cleaned = cleaned[:32000] + '…'
    return escape(cleaned)


def _styles_xml(font_name: str) -> str:
    fn = escape(font_name, _ATTRIBUTE)
    # Fonts:
    # 0: norm 10pt, 1: title 13pt bold, 2: meta 10pt #555555, 3: bold 10pt, 4: dim 10pt #7F8C8D,
    # 5: differ 10pt #922B21, 6: warn 10pt #9A7D0A, 7: link 10pt #0563C1 underline,
    # 8: out_diff #B9770E bold, 9: out_miss #922B21 bold, 10: out_ambig #6C3483 bold, 11: out_fail #7D6608 bold, 12: out_same #117864 bold
    fonts = f'''<fonts count="13">
<font><sz val="10"/><name val="{fn}"/></font>
<font><b/><sz val="13"/><name val="{fn}"/></font>
<font><sz val="10"/><color rgb="FF555555"/><name val="{fn}"/></font>
<font><b/><sz val="10"/><name val="{fn}"/></font>
<font><sz val="10"/><color rgb="FF7F8C8D"/><name val="{fn}"/></font>
<font><sz val="10"/><color rgb="FF922B21"/><name val="{fn}"/></font>
<font><sz val="10"/><color rgb="FF9A7D0A"/><name val="{fn}"/></font>
<font><u/><sz val="10"/><color rgb="FF0563C1"/><name val="{fn}"/></font>
<font><b/><sz val="10"/><color rgb="FFB9770E"/><name val="{fn}"/></font>
<font><b/><sz val="10"/><color rgb="FF922B21"/><name val="{fn}"/></font>
<font><b/><sz val="10"/><color rgb="FF6C3483"/><name val="{fn}"/></font>
<font><b/><sz val="10"/><color rgb="FF7D6608"/><name val="{fn}"/></font>
<font><b/><sz val="10"/><color rgb="FF117864"/><name val="{fn}"/></font>
</fonts>'''
    # Fills: 0:none, 1:gray125 (required by Excel), 2:E9EDF4, 3:DCE6F1, 4:FCE4D6, 5:F2F4F8, 6:FADBD8, 7:FEF5E7, 8:F4F6F7, 9:FDEBD0, 10:EBDEF0, 11:FCF3CF, 12:E8F8F5
    fills = '''<fills count="13">
<fill><patternFill patternType="none"/></fill>
<fill><patternFill patternType="gray125"/></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFE9EDF4"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFDCE6F1"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFFCE4D6"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFF2F4F8"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFFADBD8"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFFEF5E7"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFF4F6F7"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFFDEBD0"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFEBDEF0"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFFCF3CF"/></patternFill></fill>
<fill><patternFill patternType="solid"><fgColor rgb="FFE8F8F5"/></patternFill></fill>
</fills>'''
    borders = '''<borders count="2">
<border><left/><right/><top/><bottom/><diagonal/></border>
<border><left style="thin"><color rgb="FFD9D9D9"/></left><right style="thin"><color rgb="FFD9D9D9"/></right><top style="thin"><color rgb="FFD9D9D9"/></top><bottom style="thin"><color rgb="FFD9D9D9"/></bottom><diagonal/></border>
</borders>'''
    xfs = '''<cellXfs count="19">
<xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
<xf numFmtId="0" fontId="1" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment vertical="top"/></xf>
<xf numFmtId="0" fontId="2" fillId="0" borderId="0" xfId="0" applyFont="1" applyAlignment="1"><alignment vertical="top"/></xf>
<xf numFmtId="0" fontId="3" fillId="2" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>
<xf numFmtId="0" fontId="3" fillId="3" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="3" fillId="4" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="3" fillId="5" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="4" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="5" fillId="6" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="6" fillId="7" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="4" fillId="8" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="7" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="8" fillId="9" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="9" fillId="6" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="10" fillId="10" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="11" fillId="11" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="12" fillId="12" borderId="1" xfId="0" applyFont="1" applyFill="1" applyBorder="1" applyAlignment="1"><alignment horizontal="center" vertical="top" wrapText="1"/></xf>
<xf numFmtId="0" fontId="0" fillId="0" borderId="1" xfId="0" applyFont="1" applyBorder="1" applyAlignment="1"><alignment vertical="top"/></xf>
</cellXfs>'''
    return (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<numFmts count="0"/>'
        f'{fonts}{fills}{borders}<cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>'
        f'{xfs}<cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles></styleSheet>'
    )


class FastSheet:
    def __init__(self, name: str, widths: List[float], freeze_row: int = 5):
        self.name = name
        self.widths = widths
        self.freeze_row = freeze_row
        self.row_num = 0
        self.merges: List[str] = []
        self.hyperlinks: List[Tuple[str, str]] = []  # (cell_ref, target_location)
        self.autofilter: Optional[str] = None
        self._buf = io.StringIO()
        self._buf.write('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>')
        self._buf.write('<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">')
        if freeze_row > 1:
            self._buf.write(f'<sheetViews><sheetView workbookViewId="0"><pane ySplit="{freeze_row - 1}" topLeftCell="A{freeze_row}" activePane="bottomLeft" state="frozen"/></sheetView></sheetViews>')
        self._buf.write('<cols>')
        for idx, w in enumerate(widths, 1):
            self._buf.write(f'<col min="{idx}" max="{idx}" width="{w:.2f}" customWidth="1"/>')
        self._buf.write('</cols><sheetData>')

    def append_row(self, cells: List[Tuple[Any, int]], height: Optional[float] = None) -> int:
        self.row_num += 1
        r = self.row_num
        ht = f' ht="{height}" customHeight="1"' if height else ''
        out = self._buf
        out.write(f'<row r="{r}"{ht}>')
        for c_idx, (val, style) in enumerate(cells, 1):
            ref = f'{_col_letter(c_idx)}{r}'
            if isinstance(val, (int, float)) and not isinstance(val, bool):
                out.write(f'<c r="{ref}" s="{style}"><v>{val}</v></c>')
            else:
                txt = '' if val is None else str(val)
                if txt:
                    out.write(f'<c r="{ref}" s="{style}" t="inlineStr"><is><t xml:space="preserve">{_xml_text(txt)}</t></is></c>')
                else:
                    out.write(f'<c r="{ref}" s="{style}"/>')
        out.write('</row>')
        return r

    def add_merge(self, ref: str) -> None:
        self.merges.append(ref)

    def add_hyperlink(self, cell_ref: str, location: str) -> None:
        self.hyperlinks.append((cell_ref, location))

    def set_autofilter(self, ref: str) -> None:
        self.autofilter = ref

    def finish_bytes(self) -> bytes:
        out = self._buf
        out.write('</sheetData>')
        if self.autofilter:
            out.write(f'<autoFilter ref="{self.autofilter}"/>')
        if self.merges:
            out.write(f'<mergeCells count="{len(self.merges)}">')
            for m in self.merges:
                out.write(f'<mergeCell ref="{m}"/>')
            out.write('</mergeCells>')
        if self.hyperlinks:
            out.write('<hyperlinks>')
            for ref, loc in self.hyperlinks:
                out.write(f'<hyperlink ref="{ref}" location="{escape(loc, _ATTRIBUTE)}"/>')
            out.write('</hyperlinks>')
        out.write('</worksheet>')
        return out.getvalue().encode('utf-8')


class FastWorkbook:
    def __init__(self, language: str = 'en'):
        self.font_name = font_of(language)
        self.sheets: List[FastSheet] = []

    def add_sheet(self, name: str, widths: List[float], freeze_row: int = 5) -> FastSheet:
        s = FastSheet(name, widths, freeze_row)
        self.sheets.append(s)
        return s

    def to_bytes(self) -> bytes:
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
            overrides = [
                '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>',
                '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>',
            ]
            wb_sheets = []
            wb_rels = ['<Relationship Id="rIdStyle" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>']
            for i, s in enumerate(self.sheets, 1):
                overrides.append(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>')
                wb_sheets.append(f'<sheet name="{escape(s.name, _ATTRIBUTE)}" sheetId="{i}" r:id="rId{i}"/>')
                wb_rels.append(f'<Relationship Id="rId{i}" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet{i}.xml"/>')
                zf.writestr(f'xl/worksheets/sheet{i}.xml', s.finish_bytes())

            zf.writestr('[Content_Types].xml', (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                '<Default Extension="xml" ContentType="application/xml"/>'
                + ''.join(overrides) + '</Types>'
            ))
            zf.writestr('_rels/.rels', (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                '<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>'
                '</Relationships>'
            ))
            zf.writestr('xl/_rels/workbook.xml.rels', (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                + ''.join(wb_rels) + '</Relationships>'
            ))
            zf.writestr('xl/workbook.xml', (
                '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                '<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships">'
                f'<sheets>{"".join(wb_sheets)}</sheets></workbook>'
            ))
            zf.writestr('xl/styles.xml', _styles_xml(self.font_name))
        return buf.getvalue()
