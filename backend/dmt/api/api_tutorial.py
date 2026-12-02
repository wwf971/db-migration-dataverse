"""The tutorial of the tool (doc/dmt_impl_tutorial.md): a doc page outside it, found where the configuration
says, shown in the tool's window. Independent of any project."""
from dmt.api.registry import api
from dmt.docpage.tutorial import tutorial_find


@api('tutorial/find', 'where the tutorial (a doc page outside the tool) is: the first place of tutorial.sourceList that answers, the portal to show, and what was tried', is_project=False)
def api_tutorial_find(ctx):
    return tutorial_find()
