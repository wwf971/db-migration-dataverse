"""The code of the test plugin note-count (tests/test_kind.py)."""
from dmt.core.error import invalid
from dmt.kind.kind_resource import PluginResource


class Resource(PluginResource):
    def action_count(self, param, taken):
        if param.get('isBroken'):
            raise invalid('it was told to break')
        note_list = [taken['note']] + list(taken.get('moreList') or [])
        count = sum(len(note['data']['lineList']) for note in note_list) * int(param.get('factor') or 1)
        return {'count': {'data': {'format': 'test.count/1', 'count': count}, 'name': f'{count} lines'}, 'summary': {'count': count}}

    def action_peek(self, param, taken):
        return {'first': taken['note']['data']['lineList'][0]}

    def export_text(self, param, item, taken):
        return {'data': f'{param.get("word") or "count"}: {item["data"]["count"]}\n', 'fileName': f'{item["record"].get("name") or "count"}'}
