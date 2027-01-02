import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def _fk(target, related, *, on=django.db.models.deletion.CASCADE, **extra):
    return models.ForeignKey(on_delete=on, related_name=related, to=target, **extra)


def _id():
    return ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID'))


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('makerspaces', '0146_member_units'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='GroupingDimension',
            fields=[
                _id(),
                ('name', models.CharField(max_length=80)),
                ('slug', models.SlugField(max_length=60)),
                ('kind', models.CharField(choices=[('list', 'List'), ('tree', 'Tree')], default='list', max_length=8)),
                ('ask_on_join', models.BooleanField(default=False)),
                ('required_on_join', models.BooleanField(default=False)),
                ('sort_order', models.PositiveIntegerField(default=0)),
                ('archived_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('makerspace', _fk('makerspaces.makerspace', 'grouping_dimensions')),
            ],
            options={
                'ordering': ['sort_order', 'name', 'pk'],
                'constraints': [models.UniqueConstraint(fields=('makerspace', 'slug'), name='uniq_grouping_dimension_slug')],
            },
        ),
        migrations.CreateModel(
            name='GroupingValue',
            fields=[
                _id(),
                ('name', models.CharField(max_length=80)),
                ('slug', models.SlugField(max_length=60)),
                ('path', models.CharField(blank=True, db_index=True, default='', max_length=512)),
                ('sort_order', models.PositiveIntegerField(default=0)),
                ('archived_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('dimension', _fk('groupings.groupingdimension', 'values')),
                ('makerspace', _fk('makerspaces.makerspace', 'grouping_values')),
                ('parent', _fk('groupings.groupingvalue', 'children', on=django.db.models.deletion.PROTECT,
                               blank=True, null=True)),
            ],
            options={
                'ordering': ['sort_order', 'name', 'pk'],
                'constraints': [models.UniqueConstraint(fields=('dimension', 'slug'), name='uniq_grouping_value_slug')],
            },
        ),
        migrations.CreateModel(
            name='MembershipGroupingValue',
            fields=[
                _id(),
                ('assigned_at', models.DateTimeField(auto_now=True)),
                ('dimension', _fk('groupings.groupingdimension', 'member_rows')),
                ('makerspace', _fk('makerspaces.makerspace', 'membership_grouping_rows')),
                ('membership', _fk('makerspaces.makerspacemembership', 'grouping_values')),
                ('value', _fk('groupings.groupingvalue', 'member_rows')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('membership', 'dimension'), name='uniq_member_grouping_dim')],
            },
        ),
        migrations.CreateModel(
            name='RequestGroupingValue',
            fields=[
                _id(),
                ('dimension', _fk('groupings.groupingdimension', 'request_rows')),
                ('makerspace', _fk('makerspaces.makerspace', 'request_grouping_rows')),
                ('request', _fk('makerspaces.membershiprequest', 'grouping_values')),
                ('value', _fk('groupings.groupingvalue', 'request_rows')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('request', 'dimension'), name='uniq_request_grouping_dim')],
            },
        ),
        migrations.CreateModel(
            name='StaffGroupingScope',
            fields=[
                _id(),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('makerspace', _fk('makerspaces.makerspace', 'staff_grouping_scope_rows')),
                ('membership', _fk('makerspaces.makerspacemembership', 'grouping_scope')),
                ('value', _fk('groupings.groupingvalue', 'staff_scopes')),
            ],
            options={
                'constraints': [models.UniqueConstraint(fields=('membership', 'value'), name='uniq_staff_grouping_value')],
            },
        ),
        migrations.CreateModel(
            name='SmartGroup',
            fields=[
                _id(),
                ('name', models.CharField(max_length=80)),
                ('description', models.CharField(blank=True, default='', max_length=240)),
                ('definition', models.JSONField(default=dict)),
                ('archived_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('created_by', _fk(settings.AUTH_USER_MODEL, '+', on=django.db.models.deletion.SET_NULL,
                                   blank=True, null=True)),
                ('makerspace', _fk('makerspaces.makerspace', 'smart_groups')),
            ],
            options={
                'ordering': ['name', 'pk'],
                'constraints': [models.UniqueConstraint(condition=models.Q(('archived_at__isnull', True)), fields=('makerspace', 'name'), name='uniq_smart_group_name')],
            },
        ),
    ]
