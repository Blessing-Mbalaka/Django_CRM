from collections import Counter
from django.db import migrations


def backfill(apps, schema_editor):
    User = apps.get_model('accounts', 'User')
    Profile = apps.get_model('academy', 'MentorProfile')
    Identity = apps.get_model('accounts', 'MentorIdentity')
    alias = schema_editor.connection.alias
    rows = list(User._base_manager.using(alias).filter(
        pk__in=Profile._base_manager.using(alias).values('user_id')).values('pk','company_id','email'))
    counts = Counter(row['email'].strip().casefold() for row in rows)
    for row in rows:
        email = row['email'].strip().casefold()
        # Ambiguous legacy addresses stay blocked in email-only authentication.
        # Do not pick one account or alter verification/approval history.
        if email and counts[email] == 1:
            Identity._base_manager.using(alias).get_or_create(user_id=row['pk'],
                defaults={'company_id':row['company_id'],'email':email})


class Migration(migrations.Migration):
    dependencies = [('accounts','0010_mentoridentity_unique_mentor_email_lower'),
                    ('academy','0008_alter_mentorshipbooking_status_and_more')]
    operations = [migrations.RunPython(backfill, migrations.RunPython.noop)]
