"""The plans of a project (doc/dmt_impl_plan.md#where-a-plan-lies): plan/{id}/plan.yaml, one folder each.
A plan is derived and can be derived again; it may be renamed and given a note. An execution makes a
copy of it, which is locked (dmt_impl_execution.md#the-plan-of-an-execution)."""
from __future__ import annotations

import os
import shutil
from typing import List

from dmt.core.error import not_found
from dmt.core.project import FOLDER_PLAN, Project
from dmt.util.fileio import yaml_read, yaml_write_atomic
from dmt.util.ids import id_new

PLAN_HEADER = 'A plan derived by db-migration-tool (doc/dmt_impl_plan.md). Derive it again rather than editing it.'


def plan_dir(project: Project, plan_id: str) -> str:
    return project.path(FOLDER_PLAN, plan_id)


def plan_save(project: Project, plan: dict) -> dict:
    plan = dict(plan)
    plan['id'] = plan.get('id') or id_new()
    yaml_write_atomic(os.path.join(plan_dir(project, plan['id']), 'plan.yaml'), plan, header=PLAN_HEADER)
    return plan


def plan_get(project: Project, plan_id: str) -> dict:
    file = os.path.join(plan_dir(project, plan_id), 'plan.yaml')
    if not os.path.isfile(file):
        raise not_found(f'no plan {plan_id}')
    return yaml_read(file, {})


def _side_summary(side) -> dict:
    """a side of a plan without the names of every table it froze: how many, and when they were listed"""
    side = dict(side or {})
    read = dict(side.get('schemaRead') or {})
    name_list = read.pop('tableNameList', None) or {}
    read['tableNameList'] = {'time': name_list.get('time'), 'count': len(name_list.get('itemList') or [])}
    side['schemaRead'] = read
    return side


def plan_summary(plan: dict) -> dict:
    problem = plan.get('problemList') or []
    return {'id': plan.get('id'), 'name': plan.get('name'), 'note': plan.get('note') or '', 'timeCreated': plan.get('timeCreated'), 'hash': plan.get('hash'),
            'source': _side_summary(plan.get('source')), 'target': _side_summary(plan.get('target')), 'category': (plan.get('schema') or {}).get('category'),
            'isExecutable': plan.get('isExecutable'), 'tableCount': len(plan.get('tableList') or []),
            'stepCount': sum(len(phase.get('stepList') or []) for phase in plan.get('phaseList') or []),
            'problemCount': {level: sum(1 for one in problem if one['level'] == level) for level in ('error', 'warning', 'note')}}


def plan_list(project: Project) -> List[dict]:
    root = project.path(FOLDER_PLAN)
    if not os.path.isdir(root):
        return []
    out = []
    for name in sorted(os.listdir(root), reverse=True):
        file = os.path.join(root, name, 'plan.yaml')
        if os.path.isfile(file):
            out.append(plan_summary(yaml_read(file, {})))
    return out


def plan_update(project: Project, plan_id: str, patch: dict) -> dict:
    """a plan's name and note; what it does is derived, not edited"""
    plan = plan_get(project, plan_id)
    for key in ('name', 'note'):
        if key in patch:
            plan[key] = patch[key]
    yaml_write_atomic(os.path.join(plan_dir(project, plan_id), 'plan.yaml'), plan, header=PLAN_HEADER)
    return plan_summary(plan)


def plan_remove(project: Project, plan_id: str) -> None:
    folder = plan_dir(project, plan_id)
    if not os.path.isdir(folder):
        raise not_found(f'no plan {plan_id}')
    shutil.rmtree(folder)
