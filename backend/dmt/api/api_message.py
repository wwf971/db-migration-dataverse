"""The apis of the messages (doc/dmt_impl_message.md)."""
from __future__ import annotations

from typing import Optional

from dmt.api.registry import api
from dmt.core.message import ACTION_BY_KIND, MessageStore, message_note, message_send


@api('message/send', 'a request sent to a resource (kind, target: its path), done and answered: { request, reply }, both kept in the log')
def api_message_send(ctx, kind: str, target: str, param: Optional[dict] = None):
    return message_send(ctx.project, kind, target, param)


@api('message/list', 'the latest messages, oldest first: all, those of a resource and of what it holds (target), or of one thread')
def api_message_list(ctx, target: Optional[str] = None, thread: Optional[str] = None, limit: int = 300):
    return {'messageList': MessageStore(ctx.project).list(target, thread, limit)}


@api('message/note', 'a message nobody asked for, kept in the log: { target, title, content, status }')
def api_message_note(ctx, title: str, target: str = '/', content: Optional[list] = None, status: str = 'info', kind: str = 'note', thread: Optional[str] = None):
    return message_note(ctx.project, target, title, content, status, kind, thread)


@api('message/action/list', 'the kinds of request there are, each with its title and the kind of resource it is sent to', is_project=False)
def api_message_action_list(ctx):
    return {'actionList': [{'kind': one.kind, 'title': one.title, 'targetKind': one.target_kind} for one in ACTION_BY_KIND.values()]}


@api('message/stat', 'how much the log holds: { count, byteCount, file }')
def api_message_stat(ctx):
    return MessageStore(ctx.project).stat()


@api('message/clear', 'the log emptied, to give its room back: every message, or all but the latest keep. What is removed is gone for good: { removed, count, byteCount }')
def api_message_clear(ctx, keep: int = 0):
    return MessageStore(ctx.project).clear(keep)
