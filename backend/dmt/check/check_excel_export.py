"""What a migration check found, as an Excel workbook (doc/chk_impl.md#the-rows-as-an-excel-workbook): of an
execution or of a report, a sheet per action chosen, in the order chosen, its rows of the outcomes chosen side
by side as the receipt shows them (dmt/check/check_sides.py: the source at the left, the rows it found at the
right, a cell that differs filled), after a sheet Summary naming each with its counts and a link to it.

A cell with nothing wrong in it (a column the same on both sides, the key a row was found by) says what it
holds, when the run kept it (same of an outcome: check_action.py row_same_list), or ＝ (same_cell: value |
equal).

A result is as large as its tables (150 000 rows of one action and more): written by dmt/util/fast_xlsx.py,
row by row. Rust writes the same workbook, cell for cell (rust-common/check/src/sides_excel.rs, used by
rust-check/src/excel_export.rs and by the Migration check execution tool; tests.test_rust_parity)."""
from __future__ import annotations

import os
from typing import Any, List, Optional, Tuple

from dmt.core.error import invalid
from dmt.util.excel import language_check, text_width, word_of
from dmt.util.excel_sheet import sheet_name_safe
from dmt.util.export_file import export_read, export_write, file_name_check
from dmt.util.fast_xlsx import (
    FastWorkbook, S_COL_HEAD, S_DIFFER, S_DIM, S_EMPTY, S_HEAD_LEFT, S_HEAD_OUTCOME,
    S_HEAD_RIGHT, S_LINK, S_META, S_NORM, S_NUM, S_OUT_AMBIGUOUS, S_OUT_DIFFERENT,
    S_OUT_FAILED, S_OUT_MISSING, S_OUT_SAME, S_TITLE, S_WARN, _col_letter,
)

EXPORT_FOLDER = ('check-excel',)
SHEET_ROW_MAX = 1_000_000
# what a cell with nothing wrong says: what it holds (when the run kept it), or ＝
SAME_CELL_LIST = ('value', 'equal')


def same_cell_check(same_cell) -> str:
    """value when none is said"""
    if same_cell is None:
        return 'value'
    if same_cell not in SAME_CELL_LIST:
        raise invalid('a cell with nothing wrong says its value or an equal sign: sameCell is value or equal')
    return same_cell

LABELS_JA = {
    'Summary': '概要',
    'Migration check result': '移行検証結果',
    'Execution': '実行',
    'Report': 'レポート',
    'State': '状態',
    'No.': 'No.',
    'Check item': '検証項目',
    'Sheet': 'シート',
    'Source table': '移行元テーブル',
    'Target table': '移行先テーブル',
    'Checked': '検証',
    'Same': '一致',
    'Different': '不一致',
    'Missing': '欠落',
    'Ambiguous': '複数該当',
    'Not judged': '判定不可',
    'Exported outcomes': '出力対象',
    'Exported rows': '出力行数',
    'Outcome': '判定',
    'Source': '移行元',
    'Target': '移行先',
    'Source row': '移行元の行',
    'Target row': '移行先の行',
    'Finds the row': '行の特定',
    'Its name': '名前',
    '(empty)': '(空)',
    'The record is not there': '参照先レコードなし',
    'A step refused it': 'ステップが拒否',
    'Empty: the row was not looked for': '空：行を検索せず',
    'No row of the target': '移行先に行なし',
    'different': '不一致',
    'missing': '欠落',
    'ambiguous': '複数該当',
    'failed': '判定不可',
    'same': '一致',
    'complete': '完了',
    'ongoing': '実行中',
    'paused': '一時停止',
    'before': '未実行',
    'Rows were truncated at the Excel sheet limit.': 'シートの行数上限のため、以降の行を省略しました。',
}

_OUTCOME_STYLE = {
    'different': S_OUT_DIFFERENT,
    'missing': S_OUT_MISSING,
    'ambiguous': S_OUT_AMBIGUOUS,
    'failed': S_OUT_FAILED,
    'same': S_OUT_SAME,
}


def _value_text(value: Any, word) -> str:
    if value is None or value == '':
        return word('(empty)')
    if isinstance(value, bool):
        return str(value).lower()
    return str(value)


def _format_cell(cell: Optional[dict], word, same_cell: str = 'equal') -> Tuple[str, int]:
    if not cell:
        return '', S_NORM
    state = cell.get('state') or ''
    if state == 'same':
        # what it holds, when that is asked for and the run kept it; else that it is the same
        if same_cell == 'value' and 'value' in cell:
            return _value_text(cell.get('value'), word), S_NORM
        return '＝', S_DIM
    if state == 'differ':
        val = _value_text(cell.get('value'), word)
        if 'after' in cell:
            return f"{val}\n→ {_value_text(cell.get('after'), word)}", S_DIFFER
        return val, S_DIFFER
    if state == 'refused':
        return f"{_value_text(cell.get('value'), word)}\n({word('A step refused it')})", S_WARN
    if state == 'not-found':
        return f"{_value_text(cell.get('value'), word)}\n({word('The record is not there')})", S_WARN
    if state == 'empty':
        return f"{word('(empty)')}\n({word('Empty: the row was not looked for')})", S_WARN
    return _value_text(cell.get('value'), word), S_NORM


def _write_action_sheet(book: FastWorkbook, sname: str, data: dict, word, same_cell: str) -> Tuple[int, bool]:
    outcomes = data['outcomes']
    sides = data['sides'] or {}
    key_list = sides.get('keyList') or []
    col_list = sides.get('columnList') or []
    group_list = sides.get('groupList') or []

    is_name_col = set()
    for group in group_list:
        for cid, cell in ((group.get('source') or {}).get('cellBy') or {}).items():
            if (cell or {}).get('part') == 'name':
                is_name_col.add(cid)
        for target in group.get('targetList') or []:
            for cid, cell in (target.get('cellBy') or {}).items():
                if (cell or {}).get('part') == 'name':
                    is_name_col.add(cid)

    side_cols = 1 + len(key_list) + len(col_list)
    total_cols = 1 + side_cols * 2
    widths = [14.0] * total_cols

    def bump(col_idx: int, text: str) -> None:
        if not text:
            return
        best = max((text_width(line) for line in str(text).splitlines()), default=0.0)
        w = max(10.0, min(42.0, best + 3.0))
        if w > widths[col_idx]:
            widths[col_idx] = w

    def side_title(side: str) -> str:
        s = sides.get(side) or {}
        tname, tlog = s.get('tableName') or '', s.get('table') or ''
        label = word('Source' if side == 'source' else 'Target')
        return f'{label}: {tname} ({tlog})' if tname and tname != tlog else f'{label}: {tlog}'

    def col_head(item: dict, side: str, is_key: bool, is_name: bool) -> str:
        disp = item.get('sourceName' if side == 'source' else 'targetName') or ''
        log = item.get(side) or ''
        h = disp or log
        if is_name:
            h += f" [{word('Its name')}]"
        if is_key:
            h += f"\n[{word('Finds the row')}]"
        if log and log != disp:
            h += f"\n{log}"
        return h

    heads = [word('Outcome'), word('Source row')]
    heads += [col_head(k, 'source', True, False) for k in key_list]
    heads += [col_head(col, 'source', False, col.get('id') in is_name_col) for col in col_list]
    heads += [word('Target row')]
    heads += [col_head(k, 'target', True, False) for k in key_list]
    heads += [col_head(col, 'target', False, col.get('id') in is_name_col) for col in col_list]

    for idx, h in enumerate(heads):
        bump(idx, h)
    for group in group_list[:200]:
        src = group.get('source') or {}
        bump(1, src.get('id') or '')
        for i, k in enumerate(key_list):
            txt, _ = _format_cell((src.get('keyBy') or {}).get(k['id']), word)
            bump(2 + i, txt)
        for i, col in enumerate(col_list):
            txt, _ = _format_cell((src.get('cellBy') or {}).get(col['id']), word)
            bump(2 + len(key_list) + i, txt)
        for target in group.get('targetList') or []:
            bump(1 + side_cols, target.get('id') or '')
            for i, k in enumerate(key_list):
                txt, _ = _format_cell((target.get('keyBy') or {}).get(k['id']), word)
                bump(2 + side_cols + i, txt)
            for i, col in enumerate(col_list):
                txt, _ = _format_cell((target.get('cellBy') or {}).get(col['id']), word)
                bump(2 + side_cols + len(key_list) + i, txt)

    sheet = book.add_sheet(sname, widths, freeze_row=5)
    sheet.append_row([(f"{word('Check item')}: {data['name']}  ({data['sourceTable']} → {data['targetTable']})", S_TITLE)], height=24)
    sheet.append_row([(f"{word('Exported outcomes')}: {', '.join(word(o) for o in outcomes)}", S_META)], height=18)

    row3 = [('', S_HEAD_OUTCOME)]
    row3 += [(side_title('source') if i == 0 else '', S_HEAD_LEFT) for i in range(side_cols)]
    row3 += [(side_title('target') if i == 0 else '', S_HEAD_RIGHT) for i in range(side_cols)]
    sheet.append_row(row3)

    row4 = [(h, S_COL_HEAD) for h in heads]
    sheet.append_row(row4)

    if total_cols > 1:
        last_col = _col_letter(total_cols)
        sheet.add_merge(f'A1:{last_col}1')
        sheet.add_merge(f'A2:{last_col}2')
    if side_cols > 1:
        sheet.add_merge(f'B3:{_col_letter(1 + side_cols)}3')
        sheet.add_merge(f'{_col_letter(2 + side_cols)}3:{_col_letter(total_cols)}3')

    row_idx = 5
    written = 0
    is_cut = False
    empty_msg = word('No row of the target')
    key_ids = [k['id'] for k in key_list]
    col_ids = [col['id'] for col in col_list]
    empty_tail = [('', S_EMPTY)] * (side_cols - 1)

    for group in group_list:
        outcome = group.get('outcome') or ''
        outcome_label = word(outcome)
        out_style = _OUTCOME_STYLE.get(outcome, S_NORM)
        src = group.get('source') or {}
        src_id = src.get('id') or ''
        src_keys = src.get('keyBy') or {}
        src_cells = src.get('cellBy') or {}
        target_list = group.get('targetList') or []
        repeat = max(1, len(target_list))
        if row_idx + repeat > SHEET_ROW_MAX:
            is_cut = True
            break
        src_part = [(outcome_label, out_style), (src_id, S_NORM)]
        for kid in key_ids:
            src_part.append(_format_cell(src_keys.get(kid), word, same_cell))
        for cid in col_ids:
            src_part.append(_format_cell(src_cells.get(cid), word, same_cell))

        for r in range(repeat):
            row = list(src_part)
            if r < len(target_list):
                target = target_list[r]
                t_keys = target.get('keyBy') or {}
                t_cells = target.get('cellBy') or {}
                row.append((target.get('id') or '', S_NORM))
                for kid in key_ids:
                    # the key a row was found by: said in the words of the source, which is what it was looked for with
                    cell, found_by = t_keys.get(kid) or {}, src_keys.get(kid) or {}
                    if same_cell == 'value' and cell.get('state') == 'same' and 'value' not in cell and found_by.get('state') == 'value':
                        row.append((_value_text(found_by.get('value'), word), S_NORM))
                    else:
                        row.append(_format_cell(t_keys.get(kid), word, same_cell))
                for cid in col_ids:
                    row.append(_format_cell(t_cells.get(cid), word, same_cell))
            else:
                row.append((empty_msg, S_EMPTY))
                row.extend(empty_tail)
            sheet.append_row(row)
            written += 1
        row_idx += repeat

    if is_cut:
        sheet.append_row([(word('Rows were truncated at the Excel sheet limit.'), S_WARN)])

    last_data_row = max(4, row_idx - 1)
    sheet.set_autofilter(f'A4:{_col_letter(total_cols)}{last_data_row}')

    return written, is_cut


def _build_workbook(title_label: str, subject_name: str, state: str, action_data: List[dict], language: str, include_summary: bool, same_cell: str) -> Tuple[bytes, int, int, bool]:
    word = word_of(LABELS_JA, language)
    book = FastWorkbook(language)

    taken: List[str] = []
    if include_summary:
        taken.append(word('Summary'))
    sheet_names: List[str] = []
    for act in action_data:
        sname = sheet_name_safe(act['name'], taken)
        taken.append(sname)
        sheet_names.append(sname)

    if include_summary:
        widths = [6.0, 28.0, 24.0, 24.0, 24.0, 11.0, 11.0, 11.0, 11.0, 11.0, 11.0, 28.0, 13.0]
        summary = book.add_sheet(word('Summary'), widths, freeze_row=5)
        summary.append_row([(f"{word('Migration check result')}: {subject_name}", S_TITLE)], height=24)
        summary.append_row([(f"{title_label} · {word('State')}: {word(state)}", S_META)], height=18)
        summary.append_row([])
        headers = [
            word('No.'), word('Check item'), word('Sheet'), word('Source table'), word('Target table'),
            word('Checked'), word('Same'), word('Different'), word('Missing'), word('Ambiguous'), word('Not judged'),
            word('Exported outcomes'), word('Exported rows'),
        ]
        summary.append_row([(h, S_COL_HEAD) for h in headers])
        summary.add_merge('A1:M1')
        summary.add_merge('A2:M2')
        for i, (act, sname) in enumerate(zip(action_data, sheet_names)):
            cnt = act['count'] or {}
            r_num = summary.append_row([
                (i + 1, S_NUM),
                (act['name'], S_NORM),
                (sname, S_LINK),
                (act['sourceTable'], S_NORM),
                (act['targetTable'], S_NORM),
                *[(cnt.get(k) or 0, S_NUM) for k in ('checked', 'same', 'different', 'missing', 'ambiguous', 'failed')],
                (', '.join(word(o) for o in act['outcomes']), S_NORM),
                (act['totalRows'], S_NUM),
            ])
            summary.add_hyperlink(f'C{r_num}', f"'{sname.replace(chr(39), chr(39) * 2)}'!A1")
        summary.set_autofilter(f'A4:M{max(4, 4 + len(action_data))}')

    total_written = 0
    any_cut = False
    for act, sname in zip(action_data, sheet_names):
        rows, cut = _write_action_sheet(book, sname, act, word, same_cell)
        total_written += rows
        any_cut = any_cut or cut

    sheet_count = len(sheet_names) + (1 if include_summary else 0)
    return book.to_bytes(), sheet_count, total_written, any_cut


def _finish_export(project, data: bytes, path: Optional[str], file_name: Optional[str], default_name: str, sheet_count: int, row_count: int, is_cut: bool) -> dict:
    if path and str(path).strip():
        os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
        with open(path, 'wb') as stream:
            stream.write(data)
        return {'path': path, 'sheetCount': sheet_count, 'rowCount': row_count, 'isCut': is_cut}
    name = file_name_check(file_name, '.xlsx', 'the file name') or f'{default_name}.xlsx'
    export_id = export_write(project, EXPORT_FOLDER, data, '.xlsx', {'fileName': name, 'sheetCount': sheet_count, 'rowCount': row_count})
    return {'exportId': export_id, 'fileName': name, 'sheetCount': sheet_count, 'rowCount': row_count, 'isCut': is_cut}


def _parse_requests(action_list: List[dict]) -> List[Tuple[str, List[str]]]:
    """the actions asked for, in their order, each with the outcomes of its rows (outcomeList: none said, those
    that are a problem), in the order the rows are listed in"""
    from dmt.check.check_action import OUTCOME_LIST, OUTCOME_PROBLEM_LIST
    from dmt.check.check_exec import ROW_ORDER
    if not isinstance(action_list, list) or not action_list:
        raise invalid('choose at least one action to export')
    out: List[Tuple[str, List[str]]] = []
    for one in action_list:
        one = one if isinstance(one, dict) else {}
        aid = one.get('id') or ''
        if not aid:
            raise invalid('each action must have an id')
        said = one.get('outcomeList')
        if said is None:
            said = list(OUTCOME_PROBLEM_LIST)
        if not isinstance(said, list) or not said:
            raise invalid(f'choose at least one outcome of the rows of {aid}: {", ".join(OUTCOME_LIST)}')
        wrong = [str(outcome) for outcome in said if outcome not in OUTCOME_LIST]
        if wrong:
            raise invalid(f'an outcome is one of {", ".join(OUTCOME_LIST)}, not {wrong[0]}')
        out.append((aid, [outcome for outcome in ROW_ORDER if outcome in said]))
    return out


def _sides_with_same(out: dict) -> dict:
    """the rows of a page side by side, those that are the same among them: check_sides answers the rows in
    which something is wrong, and a row that is the same is kept by a run as its id and the id of the row it
    found alone, so it is a line of ＝ (its key, and every column shown) between the two"""
    sides = dict(out.get('sideBySide') or {})
    group_by = {group.get('id'): group for group in sides.get('groupList') or []}
    key_same = {key['id']: {'state': 'same'} for key in sides.get('keyList') or []}
    cell_same = {column['id']: {'state': 'same'} for column in sides.get('columnList') or []}
    group_list = []
    for row in out.get('outcomeList') or []:
        if row.get('outcome') == 'same':
            group_list.append({'id': row.get('id'), 'outcome': 'same', 'source': {'id': row.get('id'), 'keyBy': key_same, 'cellBy': cell_same},
                               'targetList': [{'id': row.get('targetId') or row.get('id'), 'keyBy': key_same, 'cellBy': cell_same}]})
        elif row.get('id') in group_by:
            group_list.append(group_by[row.get('id')])
    sides['groupList'] = group_list
    return sides


def _action_data(aid: str, name: str, act: dict, outcomes: List[str], out: dict) -> dict:
    sides = _sides_with_same(out)
    return {
        'id': aid,
        'name': name or aid,
        'sourceTable': (act.get('source') or {}).get('table') or '',
        'targetTable': (act.get('target') or {}).get('table') or '',
        'count': act.get('count') or {},
        'outcomes': outcomes,
        'sides': sides,
        'totalRows': len(sides['groupList']),
    }


def exec_excel_export(project, exec_id: str, action_list: List[dict], language: str = 'en', include_summary: bool = True, path: Optional[str] = None, file_name: Optional[str] = None,
                      same_cell: Optional[str] = None) -> dict:
    from dmt.check.check_exec import CheckExec
    language, same_cell = language_check(language), same_cell_check(same_cell)
    requests = _parse_requests(action_list)
    one = CheckExec(project, exec_id)
    desc = one.describe(is_detailed=True)
    by_id = {a['id']: a for a in desc.get('actionList') or []}
    data = []
    for aid, outcomes in requests:
        if aid not in by_id:
            raise invalid(f'unknown action {aid}')
        act = by_id[aid]
        data.append(_action_data(aid, act.get('name'), act, outcomes, one.outcome_list(aid, outcomes, None, SHEET_ROW_MAX, 0, True)))
    word = word_of(LABELS_JA, language)
    raw, sheets, rows, is_cut = _build_workbook(word('Execution'), desc.get('name') or exec_id, desc.get('state') or '', data, language, include_summary, same_cell)
    return _finish_export(project, raw, path, file_name, f"{desc.get('name') or exec_id} report", sheets, rows, is_cut)


def report_excel_export(project, key: str, action_list: List[dict], language: str = 'en', include_summary: bool = True, path: Optional[str] = None, file_name: Optional[str] = None,
                        same_cell: Optional[str] = None) -> dict:
    from dmt.check.check_report import report_get, report_outcome_list, report_receipt
    language, same_cell = language_check(language), same_cell_check(same_cell)
    requests = _parse_requests(action_list)
    report = report_get(project, key)
    by_id = {((a.get('action') or {}).get('id')): a for a in report.get('actionList') or []}
    data = []
    for aid, outcomes in requests:
        report_receipt(project, key, aid)
        act = by_id.get(aid)
        if not act:
            raise invalid(f'unknown action {aid}')
        data.append(_action_data(aid, (act.get('action') or {}).get('name'), act, outcomes, report_outcome_list(project, key, aid, outcomes, None, SHEET_ROW_MAX, 0, True)))
    word = word_of(LABELS_JA, language)
    raw, sheets, rows, is_cut = _build_workbook(word('Report'), report.get('name') or key, report.get('state') or '', data, language, include_summary, same_cell)
    return _finish_export(project, raw, path, file_name, f"{report.get('name') or key} report", sheets, rows, is_cut)


def excel_download(project, export_id: str) -> dict:
    return export_read(project, EXPORT_FOLDER, export_id, '.xlsx', 'check-result.xlsx', 'The exported Excel workbook is no longer there')
