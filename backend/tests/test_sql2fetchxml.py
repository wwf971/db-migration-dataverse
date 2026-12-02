"""SQL to FetchXML: the translation (what becomes what, what is refused and where), and the queries kept
(versions, groups, the graph, renaming)."""
from __future__ import annotations

import shutil
import tempfile
import unittest
import xml.etree.ElementTree as ET

from dmt.api.registry import ApiContext, api_call
from dmt.core.project import project_init
from dmt.sql2fetchxml.sql_translate import TableLookup, sql_translate

TAG_ORDER = ['entity', 'all-attributes', 'attribute', 'order', 'filter', 'condition', 'value', 'link-entity']


def canon(xml: str) -> str:
    """a query in one line, its elements in one order of kinds (the order of the kinds of children means
    nothing to FetchXML; the order within a kind does)"""
    def walk(el) -> str:
        attr = ''.join(f' {key}="{value}"' for key, value in sorted(el.attrib.items()))
        child_list = sorted(el, key=lambda child: TAG_ORDER.index(child.tag))
        return f'<{el.tag}{attr}>{(el.text or "").strip()}{"".join(walk(child) for child in child_list)}</{el.tag}>'
    return walk(ET.fromstring(xml))


class TestTranslate(unittest.TestCase):
    def same(self, sql: str, expected: str, lookup=None) -> dict:
        out = sql_translate(sql, lookup)
        self.assertTrue(out['isOk'], out['problemList'])
        self.assertEqual(canon(out['fetchXml']), canon(expected))
        return out

    def refused(self, sql: str, word: str, at: str = '') -> dict:
        out = sql_translate(sql)
        self.assertFalse(out['isOk'])
        self.assertEqual(out['fetchXml'], '')
        error_list = [one for one in out['problemList'] if one['level'] == 'error']
        found = next((one for one in error_list if word in one['text']), None)
        self.assertIsNotNone(found, error_list)
        if at:
            self.assertEqual(sql[found['offset']:found['offset'] + len(at)], at)
        return out

    def test_columns_filter_order_top(self):
        self.same("SELECT TOP 25 name, revenue FROM account WHERE statecode = 0 AND revenue >= 100000 ORDER BY revenue DESC, name",
                  '<fetch top="25"><entity name="account"><attribute name="name"/><attribute name="revenue"/><filter type="and"><condition attribute="statecode" operator="eq" value="0"/>'
                  '<condition attribute="revenue" operator="ge" value="100000"/></filter><order attribute="revenue" descending="true"/><order attribute="name"/></entity></fetch>')

    def test_join_is_a_link_from_the_joined_table_to_its_parent_whichever_side_of_the_equal_sign(self):
        expected = ('<fetch><entity name="account"><attribute name="name"/><link-entity name="contact" from="contactid" to="primarycontactid" link-type="inner" alias="c">'
                    '<attribute name="fullname"/></link-entity></entity></fetch>')
        self.same('SELECT a.name, c.fullname FROM account a INNER JOIN contact c ON c.contactid = a.primarycontactid', expected)
        self.same('SELECT a.name, c.fullname FROM account a JOIN contact c ON a.primarycontactid = c.contactid', expected)
        self.same('SELECT a.name, c.fullname FROM account a LEFT JOIN contact c ON a.accountid = c.parentcustomerid',
                  '<fetch><entity name="account"><attribute name="name"/><link-entity name="contact" from="parentcustomerid" to="accountid" link-type="outer" alias="c">'
                  '<attribute name="fullname"/></link-entity></entity></fetch>')

    def test_join_nests_under_the_table_it_joins(self):
        self.same('SELECT c.fullname, a.name, o.fullname, m.fullname FROM contact c JOIN account a ON c.parentcustomerid = a.accountid '
                  'JOIN systemuser o ON a.createdby = o.systemuserid LEFT JOIN systemuser m ON c.modifiedby = m.systemuserid',
                  '<fetch><entity name="contact"><attribute name="fullname"/><link-entity name="account" from="accountid" to="parentcustomerid" link-type="inner" alias="a">'
                  '<attribute name="name"/><link-entity name="systemuser" from="systemuserid" to="createdby" link-type="inner" alias="o"><attribute name="fullname"/></link-entity></link-entity>'
                  '<link-entity name="systemuser" from="systemuserid" to="modifiedby" link-type="outer" alias="m"><attribute name="fullname"/></link-entity></entity></fetch>')

    def test_where_on_an_inner_joined_table_is_its_own_filter(self):
        self.same("SELECT c.fullname FROM contact c JOIN account a ON c.parentcustomerid = a.accountid WHERE a.address1_city = 'Osaka' AND c.statecode = 0",
                  '<fetch><entity name="contact"><attribute name="fullname"/><filter type="and"><condition attribute="statecode" operator="eq" value="0"/></filter>'
                  '<link-entity name="account" from="accountid" to="parentcustomerid" link-type="inner" alias="a"><filter type="and"><condition attribute="address1_city" operator="eq" value="Osaka"/>'
                  '</filter></link-entity></entity></fetch>')

    def test_where_on_an_outer_joined_table_is_tested_after_the_join(self):
        self.same('SELECT a.name FROM account a LEFT JOIN contact c ON c.parentcustomerid = a.accountid WHERE c.contactid IS NULL',
                  '<fetch><entity name="account"><attribute name="name"/><link-entity name="contact" from="parentcustomerid" to="accountid" link-type="outer" alias="c"/>'
                  '<filter type="and"><condition entityname="c" attribute="contactid" operator="null"/></filter></entity></fetch>')

    def test_on_of_a_left_join_filters_the_joined_table_only(self):
        self.same('SELECT a.name, c.fullname FROM account a LEFT JOIN contact c ON c.parentcustomerid = a.accountid AND c.statecode = 0',
                  '<fetch><entity name="account"><attribute name="name"/><link-entity name="contact" from="parentcustomerid" to="accountid" link-type="outer" alias="c">'
                  '<attribute name="fullname"/><filter type="and"><condition attribute="statecode" operator="eq" value="0"/></filter></link-entity></entity></fetch>')
        self.refused('SELECT a.name FROM account a LEFT JOIN contact c ON c.parentcustomerid = a.accountid AND a.statecode = 0', 'ON of a LEFT JOIN', 'a.statecode = 0')

    def test_and_or_in_like_between_null(self):
        self.same("SELECT name FROM account WHERE (address1_city IN ('Tokyo','Osaka') OR name LIKE 'Con%') AND numberofemployees BETWEEN 10 AND 50 AND telephone1 IS NOT NULL",
                  '<fetch><entity name="account"><attribute name="name"/><filter type="and"><filter type="or"><condition attribute="address1_city" operator="in"><value>Tokyo</value>'
                  '<value>Osaka</value></condition><condition attribute="name" operator="like" value="Con%"/></filter><condition attribute="numberofemployees" operator="between">'
                  '<value>10</value><value>50</value></condition><condition attribute="telephone1" operator="not-null"/></filter></entity></fetch>')

    def test_not_is_said_by_the_opposite_operators_and_keeps_out_empty_values(self):
        self.same("SELECT name FROM account WHERE NOT (statecode = 1 OR name IS NULL) AND 5 < numberofemployees",
                  '<fetch><entity name="account"><attribute name="name"/><filter type="and"><condition attribute="statecode" operator="ne" value="1"/>'
                  '<condition attribute="statecode" operator="not-null"/><condition attribute="name" operator="not-null"/>'
                  '<condition attribute="numberofemployees" operator="gt" value="5"/></filter></entity></fetch>')
        self.same("SELECT name FROM account WHERE name <> 'a' OR revenue > 1",
                  '<fetch><entity name="account"><attribute name="name"/><filter type="or"><filter type="and"><condition attribute="name" operator="ne" value="a"/>'
                  '<condition attribute="name" operator="not-null"/></filter><condition attribute="revenue" operator="gt" value="1"/></filter></entity></fetch>')

    def test_operators_of_fetchxml_written_as_functions(self):
        self.same('SELECT fullname FROM contact WHERE createdon = lastxdays(7) AND ownerid = CURRENT_USER AND birthdate = thismonth() AND modifiedon = infiscalperiodandyear(3, 2024)',
                  '<fetch><entity name="contact"><attribute name="fullname"/><filter type="and"><condition attribute="createdon" operator="last-x-days" value="7"/>'
                  '<condition attribute="ownerid" operator="eq-userid"/><condition attribute="birthdate" operator="this-month"/>'
                  '<condition attribute="modifiedon" operator="in-fiscal-period-and-year"><value>3</value><value>2024</value></condition></filter></entity></fetch>')
        self.refused('SELECT name FROM account WHERE createdon > lastxdays(7)', 'compared with it by = only')
        self.refused('SELECT name FROM account WHERE createdon = lastxdays()', 'takes 1 value')
        self.refused('SELECT name FROM account WHERE createdon > GETDATE()', 'operators for dates')

    def test_aggregates_and_groups(self):
        out = self.same('SELECT address1_city, COUNT(*) AS cnt, SUM(revenue) AS total, COUNT(DISTINCT industrycode) AS inds FROM account WHERE statecode = 0 GROUP BY address1_city ORDER BY cnt DESC',
                        '<fetch aggregate="true"><entity name="account"><attribute name="address1_city" groupby="true" alias="address1_city"/><attribute name="accountid" aggregate="count" alias="cnt"/>'
                        '<attribute name="revenue" aggregate="sum" alias="total"/><attribute name="industrycode" aggregate="countcolumn" distinct="true" alias="inds"/>'
                        '<filter type="and"><condition attribute="statecode" operator="eq" value="0"/></filter><order alias="cnt" descending="true"/></entity></fetch>')
        self.assertTrue(out['isAggregate'])
        self.same('SELECT YEAR(createdon) AS y, DATEPART(quarter, createdon) AS q, COUNT(1) AS n FROM opportunity GROUP BY YEAR(createdon), DATEPART(quarter, createdon) ORDER BY 1',
                  '<fetch aggregate="true"><entity name="opportunity"><attribute name="createdon" groupby="true" dategrouping="year" alias="y"/>'
                  '<attribute name="createdon" groupby="true" dategrouping="quarter" alias="q"/><attribute name="opportunityid" aggregate="count" alias="n"/><order alias="y"/></entity></fetch>')
        self.refused('SELECT ownerid, COUNT(*) FROM account GROUP BY ownerid HAVING COUNT(*) > 5', 'HAVING', 'HAVING')
        self.refused('SELECT name, COUNT(*) FROM account GROUP BY ownerid', 'neither aggregated nor in GROUP BY', 'name')

    def test_count_star_counts_the_primary_key_known_or_taken(self):
        class Lookup(TableLookup):
            is_known = True

            def table(self, logical):
                return {'primaryId': 'activityid', 'columnSet': None} if logical == 'new_visit' else None
        out = self.same('SELECT COUNT(*) AS n FROM new_visit', '<fetch aggregate="true"><entity name="new_visit"><attribute name="activityid" aggregate="count" alias="n"/></entity></fetch>', Lookup())
        self.assertEqual(out['problemList'], [])
        out = self.same('SELECT COUNT(*) AS n FROM email', '<fetch aggregate="true"><entity name="email"><attribute name="activityid" aggregate="count" alias="n"/></entity></fetch>')
        out = self.same('SELECT COUNT(*) AS n FROM new_visit', '<fetch aggregate="true"><entity name="new_visit"><attribute name="new_visitid" aggregate="count" alias="n"/></entity></fetch>')
        self.assertEqual([one['level'] for one in out['problemList']], ['note'])

    def test_paging_distinct_hints(self):
        self.same('SELECT DISTINCT name FROM dbo.account WITH (NOLOCK) ORDER BY name OFFSET 40 ROWS FETCH NEXT 20 ROWS ONLY OPTION (FORCE ORDER, HASH JOIN)',
                  '<fetch count="20" page="3" distinct="true" no-lock="true" options="ForceOrder,HashJoin"><entity name="account"><attribute name="name"/><order attribute="name"/></entity></fetch>')
        self.refused('SELECT name FROM account ORDER BY name OFFSET 30 ROWS FETCH NEXT 20 ROWS ONLY', 'whole pages')
        self.same('SELECT name FROM archive.account', '<fetch datasource="retained"><entity name="account"><attribute name="name"/></entity></fetch>')

    def test_order_by_a_joined_table(self):
        head = '<fetch top="50"><entity name="contact"><attribute name="fullname"/>'
        self.same('SELECT TOP 50 c.fullname, a.name FROM contact c JOIN account a ON c.parentcustomerid = a.accountid ORDER BY c.fullname, a.name',
                  head + '<order attribute="fullname"/><link-entity name="account" from="accountid" to="parentcustomerid" link-type="inner" alias="a"><attribute name="name"/>'
                  '<order attribute="name"/></link-entity></entity></fetch>')
        out = self.same('SELECT TOP 50 c.fullname, a.name FROM contact c JOIN account a ON c.parentcustomerid = a.accountid ORDER BY a.name, c.fullname',
                        head + '<order entityname="a" attribute="name"/><order attribute="fullname"/><link-entity name="account" from="accountid" to="parentcustomerid" link-type="inner" alias="a">'
                        '<attribute name="name"/></link-entity></entity></fetch>')
        self.assertEqual([one['level'] for one in out['problemList']], ['note'])

    def test_column_compared_with_a_column(self):
        self.same('SELECT c.fullname FROM contact c JOIN account a ON c.parentcustomerid = a.accountid WHERE a.createdon > c.createdon AND c.firstname = c.lastname',
                  '<fetch><entity name="contact"><attribute name="fullname"/><link-entity name="account" from="accountid" to="parentcustomerid" link-type="inner" alias="a"/>'
                  '<filter type="and"><condition attribute="createdon" operator="lt" valueof="a.createdon"/><condition attribute="firstname" operator="eq" valueof="lastname"/></filter></entity></fetch>')

    def test_query_inside_where(self):
        self.same('SELECT name FROM account a WHERE NOT EXISTS (SELECT 1 FROM contact c WHERE c.parentcustomerid = a.accountid AND c.statecode = 0)',
                  '<fetch><entity name="account"><attribute name="name"/><link-entity name="contact" from="parentcustomerid" to="accountid" link-type="outer" alias="c">'
                  '<filter type="and"><condition attribute="statecode" operator="eq" value="0"/></filter></link-entity>'
                  '<filter type="and"><condition entityname="c" attribute="parentcustomerid" operator="null"/></filter></entity></fetch>')
        self.same("SELECT name FROM account WHERE accountid IN (SELECT parentcustomerid FROM contact WHERE lastname = 'Sato') AND EXISTS (SELECT 1 FROM opportunity o WHERE o.customerid = account.accountid)",
                  '<fetch><entity name="account"><attribute name="name"/><link-entity name="contact" from="parentcustomerid" to="accountid" link-type="in">'
                  '<filter type="and"><condition attribute="lastname" operator="eq" value="Sato"/></filter></link-entity>'
                  '<link-entity name="opportunity" from="customerid" to="accountid" link-type="exists"/></entity></fetch>')
        self.refused('SELECT name FROM account WHERE statecode = 0 OR accountid IN (SELECT parentcustomerid FROM contact)', 'a query inside a condition')

    def test_star_and_aliases(self):
        self.same('SELECT *, a.name AS n FROM account a JOIN contact c ON c.parentcustomerid = a.accountid',
                  '<fetch><entity name="account"><all-attributes/><attribute name="name" alias="n"/>'
                  '<link-entity name="contact" from="parentcustomerid" to="accountid" link-type="inner" alias="c"><all-attributes/></link-entity></entity></fetch>')
        self.same('SELECT [Name], "AccountNumber" FROM [dbo].[Account] -- the names of FetchXML are lowercase\n/* and comments are skipped */',
                  '<fetch><entity name="account"><attribute name="name"/><attribute name="accountnumber"/></entity></fetch>')

    def test_values_are_escaped(self):
        out = sql_translate("SELECT name FROM account WHERE name = N'A&B <\"x\"> it''s'")
        self.assertIn('value="A&amp;B &lt;&quot;x&quot;&gt; it\'s"', out['fetchXml'])
        self.assertEqual(ET.fromstring(out['fetchXml']).find('.//condition').get('value'), 'A&B <"x"> it\'s')

    def test_what_fetchxml_cannot_say_is_refused_where_it_stands(self):
        self.refused('SELECT name, revenue * 2 FROM account', 'is computed', 'revenue * 2')
        self.refused("SELECT CASE WHEN statecode = 0 THEN 'a' ELSE 'b' END FROM account", 'is computed', 'CASE')
        self.refused('SELECT name FROM account UNION SELECT fullname FROM contact', 'UNION', 'UNION')
        self.refused('WITH x AS (SELECT 1) SELECT * FROM x', 'common table expression')
        self.refused('SELECT a.name FROM account a RIGHT JOIN contact c ON c.parentcustomerid = a.accountid', 'RIGHT JOIN', 'RIGHT JOIN')
        self.refused('SELECT a.name FROM account a JOIN contact c ON c.createdon > a.createdon', 'two equal columns')
        self.refused('SELECT name FROM account WHERE YEAR(createdon) = 2024', 'is computed', 'YEAR(createdon)')
        self.refused('SELECT name FROM account WHERE name = NULL', 'IS NULL')
        self.refused("UPDATE account SET name = 'x'", 'only SELECT')
        # a batch of SQL Server: variables, a statement built as text and run by EXEC
        self.refused("DECLARE @s nvarchar(max) = N'SELECT name FROM account'\nEXEC(@s)", 'T-SQL batch', 'DECLARE')
        self.refused("EXEC sp_executesql N'SELECT name FROM account'", 'T-SQL batch', 'EXEC')
        self.refused('SELECT name FROM account; SELECT name FROM contact', 'one statement')
        self.refused('SELECT ROW_NUMBER() OVER (ORDER BY name) FROM account', 'is computed')
        self.refused('SELECT name FROM account a, contact c', 'comma')

    def test_an_error_says_whether_the_sql_is_wrong_or_valid_and_beyond_fetchxml(self):
        def kinds(sql):
            out = sql_translate(sql)
            return out['isSqlValid'], [one['kind'] for one in out['problemList'] if one['level'] == 'error']
        # valid SQL that FetchXML cannot say: the statement is said to be valid, each part refused by its name
        self.assertEqual(kinds('SELECT ownerid, COUNT(*) AS n FROM account GROUP BY ownerid HAVING COUNT(*) > 5'), (True, ['fetchxml']))
        self.assertEqual(kinds('SELECT name, revenue * 2 FROM account a FULL JOIN contact c ON c.x = a.y'), (True, ['fetchxml', 'fetchxml']))
        self.assertEqual(kinds('SELECT name FROM account UNION SELECT fullname FROM contact'), (True, ['fetchxml']))
        self.assertEqual(kinds('WITH x AS (SELECT 1) SELECT * FROM x'), (True, ['fetchxml']))
        # the statement itself is wrong
        self.assertEqual(kinds('SELECT name FROM account WHERE'), (False, ['sql']))
        self.assertEqual(kinds('SELECT x.name FROM account a'), (False, ['sql']))
        self.assertEqual(kinds('SELECT name, COUNT(*) FROM account GROUP BY ownerid'), (False, ['sql']))
        # a warning and a note have no kind, and a statement translated is valid
        out = sql_translate('SELECT COUNT(*) AS n FROM account WHERE modifiedon >= @since')
        self.assertEqual((out['isOk'], out['isSqlValid'], [one['kind'] for one in out['problemList']]), (True, True, ['', '']))

    def test_every_problem_of_a_statement_is_listed_with_its_place(self):
        sql = 'SELECT name,\n  revenue * 2\nFROM account\nWHERE statecode = \'x'
        out = sql_translate(sql)
        self.assertEqual([(one['line'], one['column']) for one in out['problemList']], [(4, 19)])
        out = sql_translate('SELECT name, revenue * 2 FROM account a FULL JOIN contact c ON c.x = a.y HAVING COUNT(*) > 1')
        self.assertEqual(len([one for one in out['problemList'] if one['level'] == 'error']), 3)
        out = sql_translate('SELECT name FROM account WHERE modifiedon >= @since')
        self.assertTrue(out['isOk'])
        self.assertEqual([one['level'] for one in out['problemList']], ['warning'])
        self.assertEqual(sql_translate('')['problemList'][0]['text'], 'there is no SQL to translate')


def call(project, api_name, **param):
    answer = api_call(api_name, param, ApiContext(project.root))
    if answer['code'] != 0:
        raise AssertionError(f"{api_name}: {answer['message']}")
    return answer['data']


class TestQueryStore(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix='dmt-sql-')
        self.project = project_init(self.dir, 'sql')

    def tearDown(self):
        shutil.rmtree(self.dir, ignore_errors=True)

    def test_nothing_is_made_before_the_first_query(self):
        self.assertEqual(call(self.project, 'sql2fetchxml/query/list'), {'queryList': [], 'groupList': [], 'tsqlList': []})
        self.assertEqual([one['path'] for one in call(self.project, 'sql2fetchxml/graph')['nodeList']], ['/sql2fetchxml', '/sql2fetchxml/playground', '/sql2fetchxml/tsql', '/sql2fetchxml/fetchxml', '/sql2fetchxml/fetchxml/playground', '/sql2fetchxml/csharp', '/sql2fetchxml/csharp/playground',
                          '/sql2fetchxml/javascript', '/sql2fetchxml/javascript/playground', '/sql2fetchxml/runtime', '/sql2fetchxml/runtime/fetchxml',
                          '/sql2fetchxml/runtime/csharp-dataverse-client', '/sql2fetchxml/runtime/csharp-xrm-tooling', '/sql2fetchxml/runtime/javascript-node-webapi'])
        self.project.reload()
        self.assertNotIn('sql2fetchxml', self.project.data)

    def test_query_kept_with_versions_of_its_text(self):
        query = call(self.project, 'sql2fetchxml/query/create', sql='SELECT name FROM account', description='the accounts', metadata={'ticket': 'A-1', 'tags': ['x'], 'n': 3})
        qid = query['id']
        self.assertRegex(qid, r'^[0-9a-z]{8,}$')
        self.assertEqual(query['name'], 'Query 1')
        self.assertEqual(len(query['versionList']), 1)
        # the same text again is no version; what is said of the query has none either
        call(self.project, 'sql2fetchxml/query/update', id=qid, sql='SELECT name FROM account', description='every account')
        query = call(self.project, 'sql2fetchxml/query/update', id=qid, sql='SELECT name, revenue FROM account', note='with the revenue')
        self.assertEqual([one['note'] for one in query['versionList']], ['with the revenue', 'made'])
        self.assertEqual(query['description'], 'every account')
        self.assertEqual(query['metadata'], {'ticket': 'A-1', 'tags': ['x'], 'n': 3})
        first = query['versionList'][-1]['versionId']
        self.assertEqual(call(self.project, 'sql2fetchxml/query/get', id=qid, version=first)['sql'], 'SELECT name FROM account')
        # the head moved back: the text of the query is the first again; the later version stays
        query = call(self.project, 'sql2fetchxml/query/head/set', id=qid, version=first)
        self.assertEqual(query['sql'], 'SELECT name FROM account')
        self.assertEqual(len(query['versionList']), 2)
        later = next(one['versionId'] for one in query['versionList'] if not one['isHead'])
        query = call(self.project, 'sql2fetchxml/query/version/remove', id=qid, version=later)
        self.assertEqual(len(query['versionList']), 1)
        self.assertEqual(call(self.project, 'sql2fetchxml/query/list')['queryList'][0]['versionCount'], 1)
        self.assertNotEqual(api_call('sql2fetchxml/query/version/remove', {'id': qid, 'version': first}, ApiContext(self.project.root))['code'], 0)

    def test_query_is_an_item_of_a_frontend_object_as_the_asset_layer_keeps_one(self):
        import os
        from dmt.schema.frontend_object import FrontendObject
        query = call(self.project, 'sql2fetchxml/query/create', sql='SELECT 1 FROM account', name='Counts 件数')
        self.project.reload()
        obj = FrontendObject(self.project.doc_dir, self.project.data['sql2fetchxml']['object'])
        self.assertEqual(obj.type_id, 'db-migration.sql2fetchxml')
        record = obj.record_of(f'query.{query["id"]}')
        self.assertEqual((record['kind'], record['name'], record['partition'], record['pathList']), ('sql-query', 'Counts 件数', 'main', [f'/query/{query["id"]}']))
        folder = obj.item_dir_of(record['itemId'])
        self.assertEqual(os.path.relpath(folder, obj.item_dir), os.path.join('main', 'query', record['itemId']))
        self.assertEqual(sorted(name.rsplit('.', 1)[1] for name in os.listdir(folder)), ['sql', 'yaml'])

    def test_groups_and_the_graph(self):
        group = call(self.project, 'sql2fetchxml/group/create', name='Checks', description='run after a load')
        one = call(self.project, 'sql2fetchxml/query/create', sql='SELECT 1 FROM account', group=group['id'])
        two = call(self.project, 'sql2fetchxml/query/create', sql='SELECT 2 FROM account')
        graph = call(self.project, 'sql2fetchxml/graph')
        parent_by = {node['path']: node['parent'] for node in graph['nodeList']}
        self.assertEqual(parent_by[one['path']], group['path'])
        # a query and a group stand under the conversion they are written as, after its playground
        self.assertEqual(parent_by[two['path']], '/sql2fetchxml/fetchxml')
        self.assertEqual(parent_by[group['path']], '/sql2fetchxml/fetchxml')
        self.assertEqual([node['path'] for node in graph['nodeList'] if node.get('isTree')], [group['path'], one['path'], two['path']])
        self.assertEqual(call(self.project, 'sql2fetchxml/query/list')['groupList'][0]['queryCount'], 1)
        # moved by what is said of it: the path of a query never changes
        call(self.project, 'sql2fetchxml/query/update', id=two['id'], group=group['id'])
        call(self.project, 'resource/rename', path=one['path'], name='First')
        call(self.project, 'resource/rename', path=group['path'], name='Checks after a load')
        listed = call(self.project, 'sql2fetchxml/query/list')
        self.assertEqual([(item['name'], item['group']) for item in listed['queryList']], [('First', group['id']), ('Query 2', group['id'])])
        self.assertEqual(listed['groupList'][0]['name'], 'Checks after a load')
        # a group removed leaves its queries, in no group
        call(self.project, 'sql2fetchxml/group/remove', id=group['id'])
        listed = call(self.project, 'sql2fetchxml/query/list')
        self.assertEqual([item['group'] for item in listed['queryList']], [None, None])
        call(self.project, 'sql2fetchxml/query/remove', id=one['id'])
        self.assertEqual([item['id'] for item in call(self.project, 'sql2fetchxml/query/list')['queryList']], [two['id']])

    def test_the_tree_of_a_conversion_is_put_in_order(self):
        key_of = lambda item, kind='query': f'{kind}:{item["id"]}'  # noqa: E731

        def tree(target='fetchxml'):
            """the names of the tree of a conversion as it stands: a group with its queries in brackets"""
            listed = call(self.project, 'sql2fetchxml/graph')['nodeList']
            top = [node for node in listed if node['parent'] == f'/sql2fetchxml/{target}' and node.get('isTree')]
            return [node['label'] + (str([one['label'] for one in listed if one['parent'] == node['path']]) if node['kind'] == 'sql-group' else '') for node in top]
        a = call(self.project, 'sql2fetchxml/query/create', sql='SELECT 1 FROM account', name='a')
        b = call(self.project, 'sql2fetchxml/query/create', sql='SELECT 2 FROM account', name='b')
        c = call(self.project, 'sql2fetchxml/query/create', sql='SELECT 3 FROM account', name='c')
        g = call(self.project, 'sql2fetchxml/group/create', name='g')
        program = call(self.project, 'sql2fetchxml/query/create', sql='select name from account', name='p', target='csharp')
        # as they were made: each the last of its conversion
        self.assertEqual((tree(), tree('csharp')), (['a', 'b', 'c', 'g[]'], ['p']))
        # put right before another, right after one, and the last
        call(self.project, 'sql2fetchxml/tree/move', key=key_of(c), before=key_of(a))
        self.assertEqual(tree(), ['c', 'a', 'b', 'g[]'])
        call(self.project, 'sql2fetchxml/tree/move', key=key_of(g, 'group'), after=key_of(c))
        self.assertEqual(tree(), ['c', 'g[]', 'a', 'b'])
        moved = call(self.project, 'sql2fetchxml/tree/move', key=key_of(c))
        self.assertEqual(tree(), ['g[]', 'a', 'b', 'c'])
        # only what is moved gets another rank
        ranks = {one['name']: one['rank'] for one in call(self.project, 'sql2fetchxml/query/list')['queryList'] if one['target'] == 'fetchxml'}
        self.assertEqual((moved['rank'], sorted(ranks, key=ranks.get)), (ranks['c'], ['a', 'b', 'c']))
        # into a group: the last there, or at the place named
        call(self.project, 'sql2fetchxml/tree/move', key=key_of(a), parent=key_of(g, 'group'))
        call(self.project, 'sql2fetchxml/tree/move', key=key_of(b), parent=key_of(g, 'group'))
        call(self.project, 'sql2fetchxml/tree/move', key=key_of(c), parent=key_of(g, 'group'), before=key_of(b))
        self.assertEqual(tree(), ["g['a', 'c', 'b']"])
        self.assertEqual([one['group'] for one in call(self.project, 'sql2fetchxml/query/list')['queryList'] if one['target'] == 'fetchxml'], [g['id']] * 3)
        # out of it again, among the groups
        call(self.project, 'sql2fetchxml/tree/move', key=key_of(c), before=key_of(g, 'group'))
        self.assertEqual(tree(), ['c', "g['a', 'b']"])
        # a group is of one conversion: a query written as another does not stand in it, and a group not in a group
        for param, word in (({'key': key_of(program), 'parent': key_of(g, 'group')}, 'of its own conversion'), ({'key': key_of(g, 'group'), 'parent': key_of(g, 'group')}, 'not in another group'),
                            ({'key': key_of(c), 'parent': key_of(g, 'group'), 'before': key_of(program)}, 'does not stand at that place'), ({'key': 'query:none'}, 'nothing in the tree')):
            answer = api_call('sql2fetchxml/tree/move', param, ApiContext(self.project.root))
            self.assertNotEqual(answer['code'], 0, param)
            self.assertIn(word, answer['message'])
        # written as something else, a query leaves its group and is the last of the other conversion
        call(self.project, 'sql2fetchxml/query/update', id=a['id'], target='csharp')
        self.assertEqual((tree(), tree('csharp')), (['c', "g['b']"], ['p', 'a']))
        self.assertIsNone(call(self.project, 'sql2fetchxml/query/get', id=a['id'])['group'])
        # a group of the other conversion, made there; a group removed leaves its queries after the rest, in their order
        other = call(self.project, 'sql2fetchxml/group/create', name='programs', target='csharp')
        self.assertEqual((other['target'], tree('csharp')), ('csharp', ['p', 'a', 'programs[]']))
        call(self.project, 'sql2fetchxml/tree/move', key=key_of(c), parent=key_of(g, 'group'))
        call(self.project, 'sql2fetchxml/group/remove', id=g['id'])
        self.assertEqual(tree(), ['b', 'c'])

    def test_the_list_of_the_queries_is_their_tree_read_top_to_bottom(self):
        """a flat list of the queries of a conversion (its page) stands as its tree does, so a row dragged
        there is put where the tree shows it: the groups and the queries in no group by rank, a group's
        queries where it stands"""
        key_of = lambda item, kind='query': f'{kind}:{item["id"]}'  # noqa: E731
        made = {name: call(self.project, 'sql2fetchxml/query/create', sql=f'SELECT {index} FROM account', name=name) for index, name in enumerate(('u', 'x', 'y', 'z'), 1)}
        first, second = (call(self.project, 'sql2fetchxml/group/create', name=name) for name in ('first', 'second'))
        call(self.project, 'sql2fetchxml/tree/move', key=key_of(made['x']), parent=key_of(second, 'group'))
        call(self.project, 'sql2fetchxml/tree/move', key=key_of(made['z']), parent=key_of(second, 'group'), before=key_of(made['x']))
        call(self.project, 'sql2fetchxml/tree/move', key=key_of(made['y']), parent=key_of(first, 'group'))
        # second, u, first: whatever the ids of the groups
        call(self.project, 'sql2fetchxml/tree/move', key=key_of(second, 'group'), before=key_of(made['u']))
        listed = call(self.project, 'sql2fetchxml/query/list')
        self.assertEqual([one['name'] for one in listed['queryList']], ['z', 'x', 'u', 'y'])
        self.assertEqual([one['name'] for one in listed['groupList']], ['second', 'first'])
        call(self.project, 'sql2fetchxml/tree/move', key=key_of(made['u']), before=key_of(second, 'group'))
        self.assertEqual([one['name'] for one in call(self.project, 'sql2fetchxml/query/list')['queryList']], ['u', 'z', 'x', 'y'])

    def test_what_is_wrong_is_refused(self):
        ctx = ApiContext(self.project.root)
        self.assertEqual(api_call('sql2fetchxml/query/create', {'sql': 'SELECT 1', 'metadata': ['a']}, ctx)['code'], -1)
        self.assertEqual(api_call('sql2fetchxml/query/create', {'sql': 'SELECT 1', 'group': 'nope'}, ctx)['code'], -2)
        self.assertEqual(api_call('sql2fetchxml/query/get', {'id': 'nope'}, ctx)['code'], -2)
        translation = call(self.project, 'sql2fetchxml/translate', sql='SELECT name FROM account')
        self.assertTrue(translation['isOk'])


if __name__ == '__main__':
    unittest.main()
