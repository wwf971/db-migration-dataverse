"""The apis of plans (doc/dmt_impl_plan.md)."""
from __future__ import annotations

from typing import Optional

from dmt.api.registry import api
from dmt.plan.derive import plan_derive
from dmt.plan.store import plan_get, plan_list, plan_remove, plan_save, plan_summary, plan_update


@api('plan/derive', 'a plan derived from the migration schema and what was read of the two databases, and kept')
def api_plan_derive(ctx, source: str, target: str, category: Optional[str] = None, option: Optional[dict] = None, name: str = '', isSaved: bool = True):
    plan = plan_derive(ctx.project, source, target, category, option, name)
    if isSaved:
        plan = plan_save(ctx.project, plan)
    return {'summary': plan_summary(plan), 'plan': plan}


@api('plan/list', 'the plans of the project, the latest first')
def api_plan_list(ctx):
    return {'planList': plan_list(ctx.project)}


@api('plan/get', 'one plan, whole')
def api_plan_get(ctx, id: str):
    plan = plan_get(ctx.project, id)
    return {'summary': plan_summary(plan), 'plan': plan}


@api('plan/update', 'the name and the note of a plan (what it does is derived, not edited)')
def api_plan_update(ctx, id: str, name: Optional[str] = None, note: Optional[str] = None):
    patch = {key: value for key, value in (('name', name), ('note', note)) if value is not None}
    return plan_update(ctx.project, id, patch)


@api('plan/remove', 'a plan removed (the executions made from it keep their copies)')
def api_plan_remove(ctx, id: str):
    plan_remove(ctx.project, id)
    return {}
