"""The plugins of the tool run through their hosts (doc/dmt_core_resource.md#either-main-program-runs-any-plugin): every
test of Migration order planning, ER diagram visualization and Option set listing again, the plugin a child process
handed what it takes. What the main program of another language has to do is what dmt/kind/kind_host.py does here."""
from __future__ import annotations

import os

import tests.test_plugin_er_diagram as er_diagram
import tests.test_plugin_mig_order as mig_order
import tests.test_plugin_option_set_listing as option_set_listing

HOSTED = 'mig-order-planning,er-diagram-visualization,option-set-listing'


class Hosted:
    def setUp(self):
        before = os.environ.get('DMT_KIND_HOSTED')
        os.environ['DMT_KIND_HOSTED'] = HOSTED
        self.addCleanup(self._hosted_restore, before)
        super().setUp()

    def _hosted_restore(self, before):
        from dmt.kind.kind_declare import kind_set_reset
        from dmt.kind.kind_host import host_stop_all
        host_stop_all()
        if before is None:
            os.environ.pop('DMT_KIND_HOSTED', None)
        else:
            os.environ['DMT_KIND_HOSTED'] = before
        kind_set_reset()

    def test_it_is_hosted(self):
        said = {kind['id']: kind.get('isHosted') for kind in self.call('kind/list')['kindList']}
        self.assertEqual([said[one] for one in HOSTED.split(',')], [True, True, True])


class TestMigOrderPlanningHosted(Hosted, mig_order.TestMigOrderPlanning):
    pass


class TestErDiagramVisualizationHosted(Hosted, er_diagram.TestErDiagramVisualization):
    pass


class TestOptionSetListingHosted(Hosted, option_set_listing.TestOptionSetListing):
    pass
