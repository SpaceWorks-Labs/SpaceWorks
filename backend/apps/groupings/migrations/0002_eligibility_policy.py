import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('groupings', '0001_initial'),
        ('makerspaces', '0146_member_units'),
    ]

    operations = [
        migrations.CreateModel(
            name='EligibilityPolicy',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('area', models.CharField(max_length=24)),
                ('item_key', models.CharField(blank=True, default='', max_length=64)),
                ('rule', models.JSONField(default=dict)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('makerspace', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE,
                                                 related_name='eligibility_policies', to='makerspaces.makerspace')),
            ],
            options={
                'ordering': ['area', 'item_key', 'pk'],
                'constraints': [models.UniqueConstraint(fields=('makerspace', 'area', 'item_key'),
                                                        name='uniq_eligibility_policy_scope')],
            },
        ),
    ]
