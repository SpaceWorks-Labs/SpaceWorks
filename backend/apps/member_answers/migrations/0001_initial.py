import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    initial = True

    dependencies = [
        ('makerspaces', '0160_plan_renewal_smart_group'),
    ]

    operations = [
        migrations.CreateModel(
            name='MemberAnswer',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('question_key', models.CharField(max_length=64)),
                ('question_type', models.CharField(max_length=32)),
                ('label', models.CharField(blank=True, default='', max_length=300)),
                ('value', models.TextField(blank=True, default='')),
                ('source', models.CharField(choices=[('request', 'Join request'), ('renewal', 'Renewal re-ask'), ('member', 'Member'), ('staff', 'Staff')], default='request', max_length=16)),
                ('answered_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('makerspace', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='makerspaces.makerspace')),
                ('membership', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='durable_answers', to='makerspaces.makerspacemembership')),
                ('source_request', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='makerspaces.membershiprequest')),
            ],
            options={
                'ordering': ['membership_id', 'question_key'],
            },
        ),
        migrations.CreateModel(
            name='MemberDetailsReminder',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('sent_count', models.PositiveSmallIntegerField(default=0)),
                ('last_sent_at', models.DateTimeField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('makerspace', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='+', to='makerspaces.makerspace')),
                ('membership', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='details_reminder', to='makerspaces.makerspacemembership')),
            ],
        ),
        migrations.AddIndex(
            model_name='memberanswer',
            index=models.Index(fields=['makerspace', 'membership'], name='member_answer_space_member'),
        ),
        migrations.AddConstraint(
            model_name='memberanswer',
            constraint=models.UniqueConstraint(fields=('membership', 'question_key'), name='uniq_member_answer_key'),
        ),
    ]
