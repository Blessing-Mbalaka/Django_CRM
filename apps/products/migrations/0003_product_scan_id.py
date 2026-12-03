import uuid
from django.db import migrations, models


def assign_scan_ids(apps, schema_editor):
    Product = apps.get_model('products', 'Product')
    for product in Product.objects.using(schema_editor.connection.alias).all().iterator():
        product.scan_id = uuid.uuid4()
        product.save(update_fields=['scan_id'], using=schema_editor.connection.alias)


class Migration(migrations.Migration):
    dependencies = [('products', '0002_product_company_alter_product_sku_and_more')]
    operations = [
        migrations.AddField('product', 'scan_id', models.UUIDField(null=True, unique=True, editable=False)),
        migrations.RunPython(assign_scan_ids, migrations.RunPython.noop),
        migrations.AlterField('product', 'scan_id', models.UUIDField(default=uuid.uuid4, unique=True, editable=False)),
    ]
