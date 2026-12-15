"""A connection and a connection pool as resources of the framework (doc/dmt_core_resource.md#one-api): each holds
no item of its own; what was done on one (it was tested) is what Activity keeps of it (core_activity.py). They
keep their data their own way (dmt/core/resource.py): this is what they answer.
"""
from __future__ import annotations

from typing import List, Optional

from dmt.core.error import refused
from dmt.kind.kind_resource import Resource, kind_implement


class _ActivityResource(Resource):
    store_name = ''
    path_prefix = ''

    def __init__(self, project, resource_id: str):
        super().__init__(project, resource_id)
        self.record = self._store(project).get(resource_id)

    @classmethod
    def _store(cls, project):
        from dmt.core import resource
        return getattr(resource, cls.store_name)(project)

    @classmethod
    def resource_list(cls, project, kind: dict) -> List[dict]:
        return [{'kind': kind['id'], 'id': one['id'], 'name': one.get('name') or one['id']} for one in cls._store(project).list()]

    @property
    def name(self) -> str:
        return self.record.get('name') or self.id

    def execution_list(self) -> List[dict]:
        from dmt.kind.core_activity import activity_execution_list
        return activity_execution_list(self.project, self, f'{self.path_prefix}{self.id}')

    def execution_find(self, execution_id: str) -> Optional[dict]:
        return next((one for one in self.execution_list() if one['id'] == execution_id), None)

    def execution_remove(self, execution_id: str) -> dict:
        raise refused(f'what was done on a {self.kind["label"].lower()} is kept by Activity: it goes when the log of Activity is cleared')


@kind_implement('connection')
class ConnectionResource(_ActivityResource):
    store_name = 'ConnectionStore'
    path_prefix = '/connection/'


@kind_implement('pool')
class PoolResource(_ActivityResource):
    store_name = 'PoolStore'
    path_prefix = '/pool/'
