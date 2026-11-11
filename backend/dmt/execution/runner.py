"""One run of an execution: the drivers opened, the engine started on the locked plan, the report
written when the execution completes."""
from __future__ import annotations

import os
from typing import Optional

from dmt.core.error import conflict
from dmt.driver.registry import driver_of_database, driver_of_pool
from dmt.execution.handler import HANDLER_BY_KIND
from dmt.run.engine import Engine
from dmt.run.instance import STATUS_COMPLETED, STATUS_RUNNING
from dmt.util.fileio import yaml_write_atomic


def execution_run(execution, scope: dict, on_event=None, signal_handler=None) -> dict:
    state = execution.state()
    if state.status == STATUS_RUNNING:
        raise conflict(f'the execution {execution.id} runs already')
    if state.status == STATUS_COMPLETED:
        raise conflict(f'the execution {execution.id} is completed')
    plan = execution.plan()
    project = execution.project
    # a side with a pool bound to the execution is worked through the connections of the pool, each
    # worker through one of them; else through the connection of its database
    pool_by_side = execution.meta.get('poolBySide') or {}
    driver_by_side = {side: driver_of_pool(project, pool_by_side[side]) if pool_by_side.get(side) else driver_of_database(project, plan[side]['database'])
                      for side in ('source', 'target')}
    option = {**{key: plan['option'].get(key) for key in ('maxConcurrency', 'taskRetryMax')}, **(execution.meta.get('option') or {})}
    # tasks at once: what the execution says; else as many as its pools have workers, when it has pools
    worker_count = max([getattr(driver, 'worker_count', 0) for driver in driver_by_side.values()])
    if worker_count and not (execution.meta.get('option') or {}).get('maxConcurrency'):
        option['maxConcurrency'] = worker_count
    scope = dict(scope or {})
    if option.get('breakpointList') and not scope.get('breakpointList'):
        scope['breakpointList'] = option['breakpointList']
    engine = Engine(execution.instance, execution.step_list(), HANDLER_BY_KIND, option=option, scope=scope,
                    shared={'plan': plan, 'driverBySide': driver_by_side,
                            'closeList': [driver.close for driver in driver_by_side.values()]},
                    on_event=on_event)
    if signal_handler:
        signal_handler(engine)
    result = engine.run()
    if execution.state().status == STATUS_COMPLETED:
        try:
            yaml_write_atomic(os.path.join(execution.dir, 'report.yaml'), execution.report(), header='The run report of the execution, written when it completed.')
        except Exception as error:
            result['reportError'] = str(error)
    return result
