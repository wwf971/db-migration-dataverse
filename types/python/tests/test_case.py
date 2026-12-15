"""The cases of the type system run in python (../../case/README.md): every case file, every question, the
answer held as far as the case says it. The same files are run by the tests of every other language."""
import copy
import glob
import os
import unittest

import yaml

from type_system import TypeDeclareError, TypeSet

CASE_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))), 'case')


def total_is_sum(value):
    total = value.get('total')
    if total is None:
        return []
    amount = sum(line.get('amount') or 0 for line in value.get('lineList') or [])
    return [] if total == amount else [{'at': '/total', 'message': f'total is {total}: its lines come to {amount}'}]


def unit_default(value):
    out = copy.deepcopy(value)
    for line in out.get('lineList') or []:
        line.setdefault('unit', 'piece')
    return out


def give(types: TypeSet, name: str) -> None:
    if name == 'case.total-is-sum':
        types.check_give(name, total_is_sum)
    elif name == 'case.unit-default':
        types.upgrade_give('shop.order', 1, 2, unit_default)
    else:
        raise AssertionError(f'a case asks for {name}, which this runner does not give')


def held(expected, actual, at='answer'):
    """what does not hold of an answer, as far as the case says it: '' when it holds"""
    if isinstance(expected, dict):
        if not isinstance(actual, dict):
            return f'{at}: {actual!r} is no map'
        for key, value in expected.items():
            if key not in actual:
                return f'{at}: no {key} in {actual!r}'
            problem = held(value, actual[key], f'{at}.{key}')
            if problem:
                return problem
        return ''
    if isinstance(expected, list):
        if not isinstance(actual, list) or len(actual) != len(expected):
            return f'{at}: {actual!r} holds not the {len(expected)} of {expected!r}'
        for index, value in enumerate(expected):
            problem = held(value, actual[index], f'{at}[{index}]')
            if problem:
                return problem
        return ''
    return '' if expected == actual and type(expected) is type(actual) or (expected == actual and not isinstance(expected, bool) and not isinstance(actual, bool)) else f'{at}: {actual!r} is not {expected!r}'


def ask(types: TypeSet, one: dict):
    said = one['ask']
    if said == 'check':
        return types.check(one['value'], one.get('type'))
    if said == 'type_of':
        return types.type_of(one['value'])
    if said == 'is_of':
        return types.is_of(one['value'], one['type'])
    if said == 'made_of':
        return types.made_of(one['type'])
    if said == 'reach':
        return types.reach(one['given'], one['asked'])
    if said == 'part_list':
        return types.part_list(one['value'], one['asked'], one.get('type'))
    if said == 'given_where_asked':
        return types.given_where_asked(one['given'], one['asked'])
    if said == 'upgrade':
        before = copy.deepcopy(one['value'])
        value, problems = types.upgrade(one['value'], one['to'])
        assert one['value'] == before, 'an upgrade changed the value it was given'
        return {'value': value, 'problems': problems}
    if said == 'problems':
        return types.problems()
    raise AssertionError(f'a case asks {said}, which this runner does not know')


class TestCase(unittest.TestCase):
    def test_every_case(self):
        path_list = sorted(glob.glob(os.path.join(CASE_DIR, '*.yaml')))
        self.assertTrue(path_list, 'no case found')
        count = 0
        for path in path_list:
            with open(path, encoding='utf-8') as file:
                case = yaml.safe_load(file)
            self.assertEqual(case['format'], 'types.case/1', path)
            types = TypeSet()
            for declaration in case.get('typeList') or []:
                types.declare(declaration, by='case', where=f'{os.path.basename(path)}: {declaration.get("id")}/{declaration.get("version")}')
            for name in case.get('giveList') or []:
                give(types, name)
            for index, one in enumerate(case.get('askList') or []):
                where = f'{os.path.basename(path)} ask {index + 1} ({one["ask"]})'
                count += 1
                if one['ask'] == 'declare':
                    if 'refused' in one:
                        with self.assertRaises(TypeDeclareError, msg=where) as raised:
                            types.declare(one['declaration'], by='case', where='the case')
                        self.assertIn(one['refused'], str(raised.exception), where)
                    else:
                        types.declare(one['declaration'], by='case', where='the case')
                    continue
                self.assertIn('answer', one, where)
                answer = ask(types, one)
                self.assertEqual(held(one['answer'], answer), '', f'{where}\n  answered: {answer!r}')
        self.assertGreater(count, 60)


class TestLoad(unittest.TestCase):
    def test_folder(self):
        import tempfile
        with tempfile.TemporaryDirectory() as folder:
            with open(os.path.join(folder, 'thing.1.yaml'), 'w', encoding='utf-8') as file:
                yaml.safe_dump({'format': 'types.type/1', 'id': 'my.thing', 'version': 1, 'label': 'Thing', 'schema': {'type': 'object'}}, file)
            with open(os.path.join(folder, 'README.md'), 'w', encoding='utf-8') as file:
                file.write('not a declaration, not read')
            types = TypeSet()
            loaded = types.load(folder, by='me')
            self.assertEqual([one['ref'] for one in loaded], ['my.thing/1'])
            self.assertEqual(types.get('my.thing/1')['by'], 'me')
            self.assertEqual([one['ref'] for one in types.list()], ['my.thing/1'])
            with self.assertRaises(TypeDeclareError):
                types.load(folder, by='again')
            with open(os.path.join(folder, 'broken.yaml'), 'w', encoding='utf-8') as file:
                file.write('format: [')
            with self.assertRaises(TypeDeclareError):
                TypeSet().load(folder)


if __name__ == '__main__':
    unittest.main()
