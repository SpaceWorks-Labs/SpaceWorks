"""Schema steps that can run twice, for migrations with ``atomic = False``.

Such a migration commits each step on its own and is recorded only after the last one. A server that stops in between
runs every step again on the next update, so a step whose work is already there must pass instead of failing.
"""
from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations


class AddFieldOnce(migrations.AddField):
    """Only for one plain column that is null or has a database default: then the column is all there is to add."""

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        model = to_state.apps.get_model(app_label, self.model_name)
        column = model._meta.get_field(self.name).column
        connection = schema_editor.connection
        with connection.cursor() as cursor:
            columns = connection.introspection.get_table_description(cursor, model._meta.db_table)
        if column not in {found.name for found in columns}:
            super().database_forwards(app_label, schema_editor, from_state, to_state)


class AddConstraintOnce(migrations.AddConstraint):
    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        table = to_state.apps.get_model(app_label, self.model_name)._meta.db_table
        connection = schema_editor.connection
        with connection.cursor() as cursor:
            constraints = connection.introspection.get_constraints(cursor, table)
        if self.constraint.name not in constraints:
            super().database_forwards(app_label, schema_editor, from_state, to_state)


class AddIndexConcurrentlyOnce(AddIndexConcurrently):
    """A build that was stopped leaves an invalid index under the same name: drop it, then build again."""

    def database_forwards(self, app_label, schema_editor, from_state, to_state):
        self._ensure_not_in_transaction(schema_editor)
        model = to_state.apps.get_model(app_label, self.model_name)
        quote = schema_editor.quote_name
        with schema_editor.connection.cursor() as cursor:
            cursor.execute(
                "SELECT indisvalid FROM pg_index WHERE indexrelid = to_regclass(%s) AND indrelid = to_regclass(%s)",
                [quote(self.index.name), quote(model._meta.db_table)],
            )
            found = cursor.fetchone()
        if found and found[0]:
            return
        if found:
            schema_editor.remove_index(model, self.index, concurrently=True)
        super().database_forwards(app_label, schema_editor, from_state, to_state)
