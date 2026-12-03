from io import BytesIO
import re
import uuid
from urllib.parse import urlsplit

from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import OperationalError
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods

from apps.accounts.access_policy import can_access_app, can_manage_tool
from apps.accounts.verification import verification_origin
from apps.products.models import Product
from apps.clients.models import Client
from functionalities.inventory.scanning import confirm_scan
from functionalities.inventory.services import stock_on_hand
from .models import InventoryScanOperation, StockLocation
from .scan_forms import ScanActionForm


def _product(request, scan_id):
    if not can_access_app(request.user, 'inventory'):
        raise PermissionDenied
    return get_object_or_404(Product, company_id=request.user.company_id, scan_id=scan_id, is_active=True, product_type=Product.Type.STOCK)


@login_required
@require_GET
def scan_lookup(request):
    if not can_access_app(request.user, 'inventory'):
        raise PermissionDenied
    value = request.GET.get('code', '').strip()[:500]
    error = ''
    if value:
        products = Product.objects.filter(company_id=request.user.company_id, is_active=True, product_type=Product.Type.STOCK)
        product = None
        # Only extract a token from a URL; never navigate to user-supplied hosts.
        try:
            token = urlsplit(value).path.rstrip('/').rsplit('/', 1)[-1]
        except ValueError:
            token = ''
        try:
            product = products.filter(scan_id=uuid.UUID(token)).first()
        except (ValueError, AttributeError):
            pass
        if not product and re.fullmatch(r'SME-\d{4,15}-\d{4}', value.upper()):
            key = int(value[4:].replace('-', ''))
            if key <= 9223372036854775807:
                product = products.filter(pk=key).first()
        # SKU is also supported for existing hardware barcode scanners.
        if not product:
            product = products.filter(sku=value).first()
            if not product:
                matches = list(products.filter(sku__iexact=value)[:2])
                if len(matches) == 1:
                    product = matches[0]
        if product:
            return redirect('inventory:scan_item', scan_id=product.scan_id)
        error = 'No active item matches this code in your company. Check the label and try again.'
    return render(request, 'inventory/scan.html', {'lookup': True, 'lookup_error': error, 'code': value})


@login_required
@require_http_methods(['GET', 'POST'])
def scan_item(request, scan_id):
    product = _product(request, scan_id)
    manage = can_manage_tool(request.user, 'inventory')
    if request.method == 'POST' and not manage:
        raise PermissionDenied
    form = ScanActionForm(request.POST if request.method == 'POST' else None, user=request.user, product=product)
    status = 200
    if request.method == 'POST':
        status = 400
        if form.is_valid():
            try:
                operation = confirm_scan(user=request.user, product=product, data=form.cleaned_data)
            except ValidationError as exc:
                form.add_error(None, ' '.join(exc.messages))
            except (Product.DoesNotExist, StockLocation.DoesNotExist, Client.DoesNotExist):
                form.add_error(None, 'This item, location or customer is no longer available. Reopen the item to refresh.')
            except OperationalError as exc:
                if 'locked' not in str(exc).lower() and 'deadlock' not in str(exc).lower():
                    raise
                status = 409
                form.add_error(None, 'Another stock update is in progress. Try this confirmation again; retries will not duplicate the action.')
            else:
                return redirect(reverse('inventory:scan_item', kwargs={'scan_id': product.scan_id}) + f'?receipt={operation.request_key}')
    receipt = None
    if request.GET.get('receipt'):
        try:
            receipt = get_object_or_404(InventoryScanOperation, company_id=request.user.company_id, actor=request.user, product=product, request_key=uuid.UUID(request.GET['receipt'])).result
        except ValueError:
            raise PermissionDenied
    locations = [{'name': loc.name, 'quantity': stock_on_hand(product=product, location=loc)} for loc in StockLocation.objects.filter(company_id=request.user.company_id, is_active=True)]
    return render(request, 'inventory/scan.html', {'product': product, 'form': form, 'locations': locations, 'can_manage': manage, 'can_sell': manage and can_manage_tool(request.user, 'sales'), 'can_invoice': manage and can_manage_tool(request.user, 'sales') and can_manage_tool(request.user, 'billing'), 'receipt': receipt}, status=status)


@login_required
@require_GET
def item_label(request, scan_id):
    product = _product(request, scan_id)
    return render(request, 'inventory/label.html', {'product': product, 'scan_url': verification_origin(request) + reverse('inventory:scan_item', kwargs={'scan_id': product.scan_id})})


@login_required
@require_GET
def item_qr(request, scan_id):
    import qrcode
    product = _product(request, scan_id)
    target = verification_origin(request) + reverse('inventory:scan_item', kwargs={'scan_id': product.scan_id})
    qr = qrcode.QRCode(error_correction=qrcode.constants.ERROR_CORRECT_M, box_size=8, border=4)
    qr.add_data(target)
    qr.make(fit=True)
    output = BytesIO()
    qr.make_image(fill_color='#123e2e', back_color='white').save(output, format='PNG')
    response = HttpResponse(output.getvalue(), content_type='image/png')
    response['X-Content-Type-Options'] = 'nosniff'
    return response
