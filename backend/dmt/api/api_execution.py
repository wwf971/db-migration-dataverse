"""The apis of executions and verifications (doc/dmt_impl_execution.md, dmt_impl_verification.md).

A run started through an api is a process of its own (isDetached, the default), so the transport
answers at once and the run outlives the ui; progress is read with execution/get and
execution/event/list."""
from __future__ import annotations

from typing import List, Optional

from dmt.api.registry import api
from dmt.core.error import conflict
from dmt.execution.execution import Execution, execution_create, execution_list, execution_update
from dmt.run.instance import STATUS_RUNNING
from dmt.verification.verification import Verification, verification_create, verification_list


def _scope(untilStep=None, untilPhase=None, stepLimit=None, breakpointList=None) -> dict:
    return {key: value for key, value in (('untilStep', untilStep), ('untilPhase', untilPhase), ('stepLimit', stepLimit),
                                           ('breakpointList', breakpointList)) if value}


@api('execution/create', 'an execution of a plan: a folder with a locked copy of the plan; pool: { source?, target? }, the pools it works through')
def api_execution_create(ctx, plan: str, name: str = '', option: Optional[dict] = None, pool: Optional[dict] = None):
    return execution_create(ctx.project, plan, name, option, pool)


@api('execution/update', 'how an execution runs, changed between its runs: option (maxConcurrency, taskRetryMax; null: the plan\'s), pool: { source?, target? } (null unbinds), name')
def api_execution_update(ctx, id: str, option: Optional[dict] = None, pool: Optional[dict] = None, name: Optional[str] = None):
    return execution_update(ctx.project, id, option, pool, name)


@api('execution/list', 'the executions of the project, the latest first')
def api_execution_list(ctx):
    return {'executionList': execution_list(ctx.project)}


@api('execution/get', 'an execution: its state, its phases and steps with their progress')
def api_execution_get(ctx, id: str):
    execution = Execution(ctx.project, id)
    out = execution.describe(is_detailed=True)
    out['verificationList'] = verification_list(execution)
    return out


@api('execution/run', 'runs (or resumes) an execution: all of it, or until a step or a phase, or a number of steps')
def api_execution_run(ctx, id: str, untilStep: Optional[str] = None, untilPhase: Optional[str] = None, stepLimit: Optional[int] = None,
                      breakpointList: Optional[List[str]] = None, isDetached: bool = True):
    execution = Execution(ctx.project, id)
    scope = _scope(untilStep, untilPhase, stepLimit, breakpointList)
    if isDetached:
        return execution.run_detached(scope)
    return execution.run(scope)


@api('execution/pause', 'asks a running execution to pause: the tasks in flight finish')
def api_execution_pause(ctx, id: str):
    return Execution(ctx.project, id).pause(by=ctx.caller)


@api('execution/stop', 'asks a running execution to stop now: what is not finished is done again on resume')
def api_execution_stop(ctx, id: str):
    return Execution(ctx.project, id).stop(by=ctx.caller)


@api('execution/event/list', 'the events of the journal of an execution, from an index')
def api_execution_event_list(ctx, id: str, since: int = 0, limit: int = 500):
    return Execution(ctx.project, id).event_list(since, limit)


@api('execution/dlq', 'the dead letters of an execution: rows refused, with the reason')
def api_execution_dlq(ctx, id: str, step: Optional[str] = None, limit: int = 1000):
    return {'dlqList': Execution(ctx.project, id).dlq(step, limit)}


@api('execution/report', 'the run report of an execution (the shape of the item report-run)')
def api_execution_report(ctx, id: str):
    return Execution(ctx.project, id).report()


@api('execution/plan', 'the locked plan of an execution')
def api_execution_plan(ctx, id: str):
    return Execution(ctx.project, id).plan()


@api('execution/note', 'a note written into the journal of an execution that is not running')
def api_execution_note(ctx, id: str, text: str):
    Execution(ctx.project, id).note(text)
    return {}


@api('verification/create', 'a verification of an execution')
def api_verification_create(ctx, execution: str, name: str = '', option: Optional[dict] = None):
    return verification_create(Execution(ctx.project, execution), name, option)


@api('verification/list', 'the verifications of an execution')
def api_verification_list(ctx, execution: str):
    return {'verificationList': verification_list(Execution(ctx.project, execution))}


@api('verification/get', 'a verification with its steps')
def api_verification_get(ctx, execution: str, id: str):
    return Verification(Execution(ctx.project, execution), id).describe(is_detailed=True)


@api('verification/run', 'runs (or resumes) a verification')
def api_verification_run(ctx, execution: str, id: str, isDetached: bool = True):
    verification = Verification(Execution(ctx.project, execution), id)
    if isDetached:
        if verification.instance.state().status == STATUS_RUNNING:
            raise conflict('it runs already')
        return verification.run_detached()
    return verification.run()


@api('verification/pause', 'asks a running verification to pause')
def api_verification_pause(ctx, execution: str, id: str):
    Verification(Execution(ctx.project, execution), id).instance.control_request('pause', ctx.caller)
    return {'requested': 'pause'}


@api('verification/report', 'the report of a verification (the shape of the item report-verify)')
def api_verification_report(ctx, execution: str, id: str):
    return Verification(Execution(ctx.project, execution), id).report()
