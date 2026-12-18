"""Positive and adversarial cases for the interprocedural D03 certificates (adapters/d03_callers.py, d03_cmscope.py).

Each case builds a synthetic repository (one module, `snippet.py`), patches the census/call-graph inputs and asks
`callers_certificate` about the one save in `target`. A caller that is unlocked, outside a transaction, unresolved,
or a callback must refuse the whole function.
"""
import ast
from textwrap import dedent

from tests.census import source_census_D03 as source
from tests.census.adapters import d03_callgraph as graph
from tests.census.adapters import d03_callers, d03_params
from tests.census.source_census_D03 import Writes

HEAD = "from contextlib import contextmanager\nfrom django.db import transaction\n"
LOCK = "row = Box.objects.select_for_update().get(pk=pk)"


def run(source_text, target="target"):
    tree = ast.parse(HEAD + dedent(source_text))
    writes = Writes("snippet.py", tree, {"state"})
    writes.visit(tree)
    site = next(s for s in writes.sites if s.kind == "save" and s.owner.name == target)
    patched = lambda: ({"snippet.py": tree}, (), tuple(writes.sites))  # noqa: E731
    saved = (source.census, graph.census, d03_params.census)
    graph.occurrences.cache_clear(); graph.file_imports.cache_clear(); graph.barrels.cache_clear()
    graph.reflective_paths.cache_clear(); d03_params.tree_parents.cache_clear()
    source.census = graph.census = d03_params.census = patched
    try:
        return d03_callers.callers_certificate(site)
    finally:
        source.census, graph.census, d03_params.census = saved
        graph.occurrences.cache_clear(); graph.file_imports.cache_clear(); graph.barrels.cache_clear()
        graph.reflective_paths.cache_clear(); d03_params.tree_parents.cache_clear()


CALLEE = f"""
def target(row):
    row.state = "x"
    row.save(update_fields=["state"])
"""
ATOMIC_CALLER = f"""
@transaction.atomic
def {{name}}(pk):
    {LOCK}
    {{call}}
"""
OWN_LOCK = f"""
def target(pk):
    {LOCK}
    row.state = "x"
    row.save(update_fields=["state"])
"""


def test_caller_locked_row_needs_every_caller_to_lock():
    one = ATOMIC_CALLER.format(name="one", call="target(row)")
    assert run(CALLEE + one) == "caller_locked_row"
    unlocked = "\ndef two(pk):\n    row = Box.objects.get(pk=pk)\n    target(row)\n"
    assert run(CALLEE + one + unlocked) is None
    assert run(CALLEE + one + "\n@transaction.atomic\ndef two(pk):\n    row = Box.objects.get(pk=pk)\n    target(row)\n") is None
    assert run(CALLEE + one.replace(".select_for_update()", "")) is None


def test_caller_locked_row_refuses_unresolved_or_escaping_references():
    one = ATOMIC_CALLER.format(name="one", call="target(row)")
    assert run(CALLEE) is None  # no caller at all: an entry point
    assert run(CALLEE + one + "\nHOOKS = [target]\n") is None
    reflective = "\nimport importlib\nFN = importlib.import_module('m')\nNAME = 'target'\n"
    assert run(CALLEE + one + reflective) is None
    assert run(CALLEE + ATOMIC_CALLER.format(name="one", call="transaction.on_commit(lambda: target(row))")) is None
    assert run(CALLEE + ATOMIC_CALLER.format(name="one", call="target(Box())")) is None


def test_caller_locked_row_follows_a_chain_of_callers_but_not_a_released_lock():
    chain = ("\ndef middle(row):\n    target(row)\n" + ATOMIC_CALLER.format(name="one", call="middle(row)"))
    assert run(CALLEE + chain) == "caller_locked_row"
    released = ("\ndef middle(row):\n    target(row)\n"
                f"\ndef one(pk):\n    with transaction.atomic():\n        {LOCK}\n    middle(row)\n")
    assert run(CALLEE + released) is None


def test_caller_atomic_row_needs_every_call_inside_a_transaction():
    atomic = "\n@transaction.atomic\ndef {name}():\n    target(1)\n"
    assert run(OWN_LOCK + atomic.format(name="one")) == "caller_atomic_row"
    assert run(OWN_LOCK + atomic.format(name="one") + "\ndef two():\n    target(2)\n") is None  # unlocked second caller
    assert run(OWN_LOCK + "\ndef one():\n    with transaction.atomic():\n        target(1)\n") == "caller_atomic_row"
    assert run(OWN_LOCK + atomic.format(name="one") + "\nHOOK = target\n") is None
    assert run(OWN_LOCK) is None
    assert run(OWN_LOCK.replace(".select_for_update()", "") + atomic.format(name="one")) is None


def test_caller_atomic_row_follows_callers_that_are_themselves_only_called_in_atomic():
    middle = "\ndef middle():\n    target(1)\n"
    top = "\n@transaction.atomic\ndef top():\n    middle()\n"
    assert run(OWN_LOCK + middle + top) == "caller_atomic_row"
    assert run(OWN_LOCK + middle + top + "\ndef bare():\n    middle()\n") is None
    assert run(OWN_LOCK + "\n@transaction.atomic\ndef top():\n    transaction.commit()\n    target(1)\n") == "caller_atomic_row"
    commit = OWN_LOCK.replace('row.state = "x"', 'transaction.commit()\n    row.state = "x"')
    assert run(commit + "\n@transaction.atomic\ndef top():\n    target(1)\n") is None


def test_helper_locked_row_reads_the_helper_body():
    helper = ("\ndef fetch(pk):\n    row = Box.objects.select_for_update().get(pk=pk)\n    with transaction.atomic():\n"
              "        Note.objects.create(box=row)\n    return row\n")
    inside = "\ndef fetch(pk):\n    with transaction.atomic():\n        return Box.objects.select_for_update().get(pk=pk)\n"
    use = '\n@transaction.atomic\ndef target(pk):\n    row = fetch(pk)\n    row.state = "x"\n    row.save(update_fields=["state"])\n'
    assert run(helper + use) == "helper_locked_row"
    assert run(inside + use) is None  # lock taken and returned inside the helper's own atomic block (round 6)
    assert run(helper.replace(".select_for_update()", "") + use) is None
    assert run(helper.replace("transaction.atomic()", "transaction.atomic(using='other')") + use) is None
    swallowing = ("\ndef fetch(pk):\n    try:\n        return Box.objects.select_for_update().get(pk=pk)\n"
                  "    except Box.DoesNotExist:\n        return None\n")
    assert run(swallowing + use) is None
    assert run(helper + use.replace("@transaction.atomic\n", "")) is None  # no transaction in the writer's frame


def test_context_manager_frames_are_atomic_only_when_the_body_proves_it():
    manager = "\n@contextmanager\ndef boundary():\n    with transaction.atomic():\n        yield\n"
    use = f"\ndef target(pk):\n    with boundary():\n        {LOCK}\n        row.state = 'x'\n        row.save(update_fields=['state'])\n"
    assert run(manager + use) == "helper_locked_row"
    assert run(manager.replace("with transaction.atomic():\n        yield", "yield") + use) is None
    assert run(manager.replace("@contextmanager\n", "") + use) is None
    stack = ("\n@contextmanager\ndef boundary():\n    with ExitStack() as stack:\n        stack.enter_context(transaction.atomic())\n"
             "        yield\n")
    assert run(stack + use) == "helper_locked_row"
    late = stack.replace("        stack.enter_context(transaction.atomic())\n        yield\n",
                         "        yield\n        stack.enter_context(transaction.atomic())\n")
    assert run(late + use) is None
    swallow = ("\n@contextmanager\ndef boundary():\n    with transaction.atomic():\n        try:\n            yield\n"
               "        except ValueError:\n            pass\n")
    assert run(swallow + use) is None


def test_public_model_method_qualifies_only_with_a_locked_self_in_every_caller():
    model = "\nclass Box(Model):\n    def retire(self):\n        self.state = 'x'\n        self.save(update_fields=['state'])\n"
    user = f"\n@transaction.atomic\ndef use(pk):\n    {LOCK}\n    row.retire()\n"
    assert run(model + user, target="retire") == "caller_locked_row"
    assert run(model + user + "\ndef bare(box):\n    box.retire()\n", target="retire") is None
    view = model.replace("(Model)", "(APIView)")
    assert run(view + user, target="retire") is None
    hook = model.replace("retire", "clean")
    assert run(hook + user.replace("retire", "clean"), target="clean") is None


IMAGE = ("\nfrom PIL import Image\n\ndef target(data):\n    image = Image.open(data).convert('RGB')\n"
         "    image.save(data, format='PNG')\n")


def test_non_model_save_needs_a_library_derived_receiver_and_no_orm_keyword():
    assert run(IMAGE) == "non_model_save"
    with_item = "\nfrom PIL import Image\n\ndef target(data):\n    with Image.open(data) as image:\n        image.save(data)\n"
    assert run(with_item) == "non_model_save"
    chained = IMAGE.replace("    image.save", "    small = image.resize((1, 1))\n    small.save").replace("image.save(data", "small.save(data")
    assert run(chained) == "non_model_save"
    assert run(IMAGE.replace("from PIL import Image", "Image = make()")) is None  # not imported from the library
    assert run(IMAGE.replace("format='PNG'", "update_fields=['state']")) is None
    assert run(IMAGE.replace("image = Image.open(data).convert('RGB')", "image = Box.objects.get(pk=data)")) is None
    assert run(IMAGE.replace("(data):", "(data, image):").replace("    image = Image.open(data).convert('RGB')\n", "")) is None
    rebound = IMAGE.replace("    image.save", "    image = Box.objects.get(pk=1)\n    image.save")
    assert run(rebound) is None
    assert run(IMAGE.replace("from PIL import Image", "from other import Image")) is None
