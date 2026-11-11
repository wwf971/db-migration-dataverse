"""The messages: a request sent to a resource, its reply under it, the log kept."""
from __future__ import annotations

import unittest

from tests.fixture import ExampleProject

from dmt.api.registry import ApiContext, api_call


class TestMessage(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.example = ExampleProject(row_count=2)
        cls.project = cls.example.project

    @classmethod
    def tearDownClass(cls):
        cls.example.close()

    def call(self, name, **param):
        return api_call(name, param, ApiContext(self.project.root))

    def test_a_test_is_a_request_and_its_result_a_reply_under_it(self):
        out = self.call('message/send', kind='connection.test', target='/connection/legacy-local')['data']
        request, reply = out['request'], out['reply']
        self.assertEqual((request['role'], request['kind'], request['target'], request['thread']), ('request', 'connection.test', '/connection/legacy-local', request['id']))
        self.assertEqual((reply['role'], reply['replyTo'], reply['thread'], reply['status']), ('reply', request['id'], request['id'], 'ok'))
        block = reply['content'][0]
        self.assertEqual((block['type'], block['name']), ('component', 'connection-identity'))
        self.assertEqual(block['data']['method'], 'local')
        # what fails is answered too, never left pending, and the log keeps both
        made = self.call('connection/create', url='http://127.0.0.1:9', auth={'kind': 'none'}, option={'retryMax': 1, 'timeoutSec': 2})['data']
        failed = self.call('message/send', kind='connection.test', target=f'/connection/{made["id"]}')['data']['reply']
        self.assertEqual(failed['status'], 'error')
        self.assertEqual(failed['content'][0]['tone'], 'error')
        listed = self.call('message/list')['data']['messageList']
        self.assertEqual([one['role'] for one in listed if one['kind'] == 'connection.test'], ['request', 'reply', 'request', 'reply'])
        self.assertEqual([one['id'] for one in self.call('message/list', target='/connection/legacy-local')['data']['messageList']], [request['id'], reply['id']])
        self.assertEqual(len(self.call('message/list', target='/connection')['data']['messageList']), 4)
        self.assertEqual(len(self.call('message/list', thread=request['id'])['data']['messageList']), 2)

    def test_a_request_goes_to_the_kind_of_resource_it_is_for(self):
        self.assertNotEqual(self.call('message/send', kind='connection.test', target='/database/legacy')['code'], 0)
        self.assertNotEqual(self.call('message/send', kind='nothing', target='/')['code'], 0)
        note = self.call('message/note', title='read by hand', target='/database/legacy')['data']
        self.assertEqual((note['role'], note['status'], note['thread']), ('note', 'info', note['id']))
