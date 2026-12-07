"""The instances of the plugins (doc/dmt_core_plugin.md#an-instance): **an instance is a folder, and
everything a plugin keeps of it lies there.**

    {workspace}/plugin/{host}/{instance}/
      plugin-instance.yaml      { format, id, plugin, version, name, host, timeCreated }
      …                         what the plugin keeps: its own to say (dmt/plugins/{plugin}/)

The folder is the truth: an instance is there when its folder holds its file, and removing the folder
removes everything of it. Nothing of one instance names another, so they never disturb one another.

A host holding one instance of each plugin (isSingle) has them without anything being written: the
instance of a plugin is then named as the plugin, and its folder is made by its first write (ensure).
Reading it never writes, so a window that may not write (doc/dmt_impl_config.md#several-windows-on-one-data-folder)
still shows it.

    YamlFolder     things of a kind a plugin keeps, one YAML file each: {instance}/{kind}/{id}.yaml
"""
from __future__ import annotations

import copy
import os
import shutil
from typing import Dict, List, Optional

from dmt.core.error import invalid, not_found, refused
from dmt.plugins.plugin_core import PluginDeclare, PluginHost, host_of, host_plugin_list, plugin_find, plugin_of
from dmt.util.fileio import dir_make, text_write_atomic, yaml_dump, yaml_read
from dmt.util.ids import id_new, slug_check, time_now

FOLDER = 'plugin'
INSTANCE_FILE = 'plugin-instance.yaml'
INSTANCE_FORMAT = 'dmt.plugin-instance/1'
INSTANCE_HEADER = ('An instance of a plugin (doc/dmt_core_plugin.md): this folder is everything it keeps.\n'
                   'Written by the tool. Removing the folder removes the instance and nothing else.')


def _write_guard() -> None:
    from dmt.schema.frontend_object_write import write_guard
    write_guard()


class PluginInstance:
    """one instance: where it lies, what its file says, the plugin it is of (None: not of this build)"""

    def __init__(self, project, host: PluginHost, instance_id: str, data: Optional[dict] = None):
        self.project = project
        self.host = host
        self.id = slug_check(instance_id, 'the id of an instance')
        self.dir = project.path(FOLDER, host.id, self.id)
        self.data = dict(data or {})

    @property
    def plugin_id(self) -> str:
        return str(self.data.get('plugin') or '')

    @property
    def plugin(self) -> Optional[PluginDeclare]:
        return plugin_find(self.plugin_id)

    @property
    def is_written(self) -> bool:
        return os.path.isfile(os.path.join(self.dir, INSTANCE_FILE))

    @property
    def name(self) -> str:
        return str(self.data.get('name') or (self.plugin.label if self.plugin else self.plugin_id) or self.id)

    @property
    def app_path(self) -> str:
        """its path in the app: {root of the host}/plugin/{instance}"""
        return f'{self.host.plugin_root}/{self.id}'

    def path(self, *part: str) -> str:
        return os.path.join(self.dir, *part)

    def ensure(self) -> 'PluginInstance':
        """its folder and its file, made by its first write"""
        if not self.is_written:
            _write_guard()
            dir_make(self.dir)
            now = time_now()
            self.data = {'format': INSTANCE_FORMAT, 'id': self.id, 'plugin': self.plugin_id, 'version': self.plugin.version if self.plugin else 1,
                         'name': self.data.get('name') or '', 'host': self.host.id, 'timeCreated': self.data.get('timeCreated') or now}
            self._file_write()
        return self

    def _file_write(self) -> None:
        head = ''.join(f'# {line}\n' for line in INSTANCE_HEADER.splitlines())
        text_write_atomic(os.path.join(self.dir, INSTANCE_FILE), head + yaml_dump(self.data))

    def rename(self, name: str) -> None:
        self.ensure()
        _write_guard()
        self.data['name'] = str(name or '').strip()
        self._file_write()

    def describe(self) -> dict:
        plugin = self.plugin
        return {'id': self.id, 'plugin': self.plugin_id, 'name': self.name, 'host': self.host.id, 'path': self.app_path, 'dir': self.dir, 'isWritten': self.is_written,
                'isKnown': bool(plugin), 'version': self.data.get('version') or (plugin.version if plugin else None), 'timeCreated': self.data.get('timeCreated'),
                **({'label': plugin.label, 'what': plugin.what, 'icon': plugin.icon} if plugin else {})}


def host_checked(project, host_id: str) -> PluginHost:
    """the host named, in a workspace it works in: a tool of another workspace is refused"""
    host = host_of(host_id)
    if host.project_check:
        host.project_check(project)
    return host


def _instance_read(project, host: PluginHost, instance_id: str) -> Optional[PluginInstance]:
    path = project.path(FOLDER, host.id, instance_id, INSTANCE_FILE)
    if not os.path.isfile(path):
        return None
    try:
        data = yaml_read(path, {}) or {}
    except Exception:
        data = {}
    return PluginInstance(project, host, instance_id, {**data, 'id': instance_id})


def instance_list(project, host_id: str) -> List[PluginInstance]:
    """the instances of a host: of a host of one instance a plugin, one per plugin it offers (written
    or not yet); else those written, in the order they were made"""
    host = host_checked(project, host_id)
    if host.is_single:
        return [_instance_read(project, host, plugin.id) or PluginInstance(project, host, plugin.id, {'plugin': plugin.id}) for plugin in host_plugin_list(host)]
    folder = project.path(FOLDER, host.id)
    found = [_instance_read(project, host, name) for name in (sorted(os.listdir(folder)) if os.path.isdir(folder) else [])]
    return sorted((one for one in found if one), key=lambda one: (str(one.data.get('timeCreated') or ''), one.id))


def instance_find(project, host_id: str, instance_id: str) -> Optional[PluginInstance]:
    host = host_checked(project, host_id)
    try:
        slug_check(instance_id)
    except ValueError:
        return None
    found = _instance_read(project, host, instance_id)
    if found:
        return found
    if host.is_single and instance_id in host.plugin_list and plugin_find(instance_id):
        return PluginInstance(project, host, instance_id, {'plugin': instance_id})
    return None


def instance_get(project, host_id: str, instance_id: str, plugin_id: str = '') -> PluginInstance:
    """the instance named; plugin_id: the plugin whose api was called: an instance of another is refused"""
    found = instance_find(project, host_id, instance_id)
    if not found:
        raise not_found(f'no plugin instance {instance_id} in {host_id}')
    if plugin_id and found.plugin_id != plugin_id:
        raise invalid(f'{instance_id} is an instance of the plugin {found.plugin_id or "?"}, not of {plugin_id}')
    return found


def instance_create(project, host_id: str, plugin_id: str, name: str = '') -> PluginInstance:
    """another instance of a plugin, in a host holding several of one: a folder of its own"""
    host = host_checked(project, host_id)
    plugin = plugin_of(plugin_id)
    if plugin.id not in host.plugin_list:
        raise invalid(f'{host.id} does not offer the plugin {plugin.id}')
    if host.is_single:
        raise refused(f'{host.id} holds one instance of each plugin: it is there already')
    taken = {one.id for one in instance_list(project, host_id)}
    count = 1
    while f'{plugin.id}-{count}' in taken:
        count += 1
    instance = PluginInstance(project, host, f'{plugin.id}-{count}', {'plugin': plugin.id, 'name': str(name or '').strip() or f'{plugin.label} {count}'})
    return instance.ensure()


def instance_remove(project, host_id: str, instance_id: str) -> dict:
    """an instance removed: its folder, whole. In a host of one instance a plugin it empties the plugin"""
    instance = instance_get(project, host_id, instance_id)
    _write_guard()
    if os.path.isdir(instance.dir):
        shutil.rmtree(instance.dir)
    return {'id': instance.id, 'plugin': instance.plugin_id}


# ---------- things of a kind an instance keeps, one YAML file each

class YamlFolder:
    """The things of one kind a plugin keeps in an instance: {instance}/{kind}/{id}.yaml, the file the
    truth. An id is given by the tool, a name is a person's.

        format     written into each file (dmt.plugin-query/1)
        word       how one is called in a message and in a default name ("Query")
        check      check(data) -> data in its form: refuses what the kind does not say
    """

    KEY_KEPT_LIST = ('format', 'id', 'timeCreated')

    def __init__(self, instance: PluginInstance, kind: str, file_format: str, word: str, check=None, header: str = ''):
        self.instance = instance
        self.kind = slug_check(kind)
        self.format = file_format
        self.word = word
        self.check = check or (lambda data: data)
        self.header = header
        self.dir = instance.path(self.kind)

    def file(self, rid: str) -> str:
        return os.path.join(self.dir, f'{slug_check(rid, "an id")}.yaml')

    def id_list(self) -> List[str]:
        if not os.path.isdir(self.dir):
            return []
        return sorted(name[:-5] for name in os.listdir(self.dir) if name.endswith('.yaml') and not name.startswith('.'))

    def find(self, rid: str) -> Optional[dict]:
        """one as its file says it; a file that is not read is answered with why (problem), never lost"""
        try:
            path = self.file(rid)
        except ValueError:
            return None
        if not os.path.isfile(path):
            return None
        try:
            data = yaml_read(path, {}) or {}
            return self.check({**data, 'id': rid})
        except Exception as error:
            return {'format': self.format, 'id': rid, 'name': rid, 'problem': f'its file is not read: {getattr(error, "message", None) or error}'}

    def get(self, rid: str) -> dict:
        found = self.find(rid)
        if not found:
            raise not_found(f'no {self.word.lower()} {rid}')
        return found

    def all(self) -> List[dict]:
        found = [one for one in (self.find(rid) for rid in self.id_list()) if one]
        return sorted(found, key=lambda one: (str(one.get('timeCreated') or ''), one['id']))

    def write(self, data: dict) -> dict:
        self.instance.ensure()
        _write_guard()
        checked = self.check(data)
        dir_make(self.dir)
        head = ''.join(f'# {line}\n' for line in self.header.splitlines())
        text_write_atomic(self.file(checked['id']), head + yaml_dump(checked))
        return checked

    def name_free(self, word: str = '') -> str:
        word = word or self.word
        taken = {one.get('name') for one in self.all()}
        count = len(taken) + 1
        while f'{word} {count}' in taken:
            count += 1
        return f'{word} {count}'

    def create(self, data: Optional[dict] = None, name: str = '') -> dict:
        now = time_now()
        body = {key: copy.deepcopy(value) for key, value in (data or {}).items() if key not in self.KEY_KEPT_LIST}
        said = str(name or body.get('name') or '').strip() or self.name_free()
        return self.write({**body, 'format': self.format, 'id': id_new(), 'name': said, 'timeCreated': now, 'timeUpdated': now})

    def update(self, rid: str, patch: dict) -> dict:
        """keys replaced (null takes one away); who it is and when it was made stay"""
        current = self.get(rid)
        if current.get('problem'):
            raise invalid(f'{current["problem"]}: put its file right, or remove it')
        if not isinstance(patch, dict):
            raise invalid('a change is a mapping of keys')
        body = dict(current)
        for key, value in patch.items():
            if key in self.KEY_KEPT_LIST:
                continue
            if value is None:
                body.pop(key, None)
            else:
                body[key] = copy.deepcopy(value)
        body['timeUpdated'] = time_now()
        return self.write(body)

    def duplicate(self, rid: str, name: str = '') -> dict:
        current = self.get(rid)
        if current.get('problem'):
            raise invalid(f'{current["problem"]}: put its file right first')
        body = {key: value for key, value in current.items() if key not in self.KEY_KEPT_LIST and key != 'timeUpdated'}
        base = name or f'{current.get("name") or self.word} (copy)'
        said, count = base, 2
        taken = {one.get('name') for one in self.all()}
        while said in taken:
            said, count = f'{base} {count}', count + 1
        return self.create(body, said)

    def remove(self, rid: str) -> dict:
        path = self.file(rid)
        if not os.path.isfile(path):
            raise not_found(f'no {self.word.lower()} {rid}')
        _write_guard()
        os.remove(path)
        return {'id': rid}


def instance_summary_list(project, host_id: str) -> List[Dict]:
    return [one.describe() for one in instance_list(project, host_id)]
