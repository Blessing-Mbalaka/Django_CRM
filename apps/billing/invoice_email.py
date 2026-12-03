"""Branded PDF snapshots and idempotent SMTP outbox delivery."""
from io import BytesIO
from html import escape
import re
from functools import partial
from datetime import timedelta
from uuid import UUID
from django import forms
from django.core.exceptions import ValidationError, PermissionDenied
from django.db import transaction
from django.utils import timezone
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image
from apps.accounts.access_policy import can_manage_tool
from apps.companies.models import Company, EmailNotification
from apps.companies.notifications import queue_notification
from apps.companies.tenancy import company_context
from .models import Invoice
from .workspace_services import profile_for
from .workspace_views import customer_details


def invoice_pdf(invoice, profile, customer):
    output=BytesIO()
    styles=getSampleStyleSheet()
    styles.add(ParagraphStyle(name='Brand',fontSize=20,leading=24,textColor=colors.HexColor('#123d2b'),spaceAfter=12))
    styles['Normal'].leading=14
    def para(value,style='Normal'):
        return Paragraph(escape(str(value or '')).replace('\n','<br/>'),styles[style])
    story=[]
    if profile.logo:
        with profile.logo.open('rb') as logo:
            image=Image(BytesIO(logo.read()))
            ratio=min(100/image.imageWidth,60/image.imageHeight)
            image.drawWidth=image.imageWidth*ratio;image.drawHeight=image.imageHeight*ratio
            story.extend([image,Spacer(1,10)])
    story.extend([para(profile.business_name,'Brand'),para('INVOICE '+str(invoice.number),'Heading1'),
        para(f'Issued: {invoice.issue_date}    Due: {invoice.due_date}    Currency: {invoice.currency}'),
        para(profile.address),para(f'{profile.email}  {profile.phone}'),
        para(f'Registration: {profile.registration_number}   VAT: {profile.vat_number}'),Spacer(1,16),
        para('BILL TO','Heading2'),para(invoice.client.name),para(customer.name),para(customer.email),
        para(customer.address),Spacer(1,14)])
    rows=[[para('Description'),para('Quantity'),para('Unit price'),para('Net total')]]
    for item in invoice.lines.all():
        rows.append([para(item.description),str(item.quantity),str(item.unit_price),str(item.net_amount)])
    table=Table(rows,colWidths=[270,65,80,85],repeatRows=1,hAlign='LEFT')
    table.setStyle(TableStyle([('BACKGROUND',(0,0),(-1,0),colors.HexColor('#edf4ef')),('VALIGN',(0,0),(-1,-1),'TOP'),
        ('LINEBELOW',(0,0),(-1,-1),.5,colors.HexColor('#d8e4da')),('TOPPADDING',(0,0),(-1,-1),9),('BOTTOMPADDING',(0,0),(-1,-1),9)]))
    story.extend([table,Spacer(1,16)])
    for label,value in [('Subtotal',invoice.subtotal),('Tax',invoice.tax_total),('Discount',invoice.discount),
                        ('Total',invoice.total),('Amount paid',invoice.amount_paid),('Balance due',invoice.balance_due)]:
        story.append(para(f'{label}: {invoice.currency} {value:.2f}','Heading3' if label in ('Total','Balance due') else 'Normal'))
    story.extend([Spacer(1,15),para('Payment details','Heading2'),para(profile.bank_name),para(profile.account_name),
        para(f'Account: {profile.account_number}   Branch: {profile.branch_code}'),para(invoice.banking or profile.banking),
        Spacer(1,10),para('Notes','Heading3'),para(invoice.notes),para('Terms','Heading3'),para(invoice.terms or profile.payment_terms)])
    def footer(canvas,document):
        canvas.saveState();canvas.setFont('Helvetica',9);canvas.setFillColor(colors.HexColor('#63756a'))
        canvas.drawString(42,25,'SME Ecosystem | '+str(invoice.number));canvas.drawRightString(A4[0]-42,25,f'Page {document.page}');canvas.restoreState()
    SimpleDocTemplate(output,pagesize=A4,rightMargin=42,leftMargin=42,topMargin=38,bottomMargin=45,
        title=str(invoice.number),author=profile.business_name).build(story,onFirstPage=footer,onLaterPages=footer)
    return output.getvalue()


def queue_invoice_email(*, user, invoice_id, recipient, request_id, test=False):
    if not can_manage_tool(user,'billing'):raise PermissionDenied('Invoicing Manage access is required.')
    recipient=forms.EmailField().clean(recipient)
    try:request_id=str(UUID(str(request_id)))
    except (ValueError,TypeError,AttributeError):raise ValidationError('Provide a valid send request identifier.')
    with transaction.atomic(),company_context(user.company_id):
        company=Company.objects.select_for_update().get(pk=user.company_id)
        if not user.is_active or not company.is_active or not user.has_verified_access:
            raise PermissionDenied('Active verified company access is required.')
        invoice=Invoice.objects.select_for_update().select_related('client').get(pk=invoice_id)
        if invoice.status in (Invoice.Status.DRAFT,Invoice.Status.VOID):raise ValidationError('Issue the invoice before sending it. Cancelled invoices cannot be sent.')
        key=f'invoice:{invoice.pk}:email:{request_id}'
        existing=EmailNotification.objects.filter(event_key=key).first()
        if existing:
            if existing.recipient.casefold()!=recipient.casefold():raise ValidationError('This request identifier was already used for another recipient.')
            if existing.status=='failed' and existing.attempts<3:
                from apps.companies.notifications import deliver_notification
                transaction.on_commit(partial(deliver_notification,existing.pk))
            return existing
        recent=EmailNotification.objects.filter(kind='invoice_sent',event_key__startswith=f'invoice:{invoice.pk}:',created_at__gte=timezone.now()-timedelta(seconds=60))
        if recent.exists():raise ValidationError('Wait 60 seconds before sending this invoice again. Retry a failed message from the outbox instead.')
        if EmailNotification.objects.filter(kind='invoice_sent',created_at__gte=timezone.now()-timedelta(hours=1)).count()>=30:
            raise ValidationError('The company has reached its hourly invoice email limit.')
        profile=profile_for(company);customer=customer_details(invoice.client)
        pdf=invoice_pdf(invoice,profile,customer)
        if len(pdf)>5*1024*1024:raise ValidationError('The PDF exceeds the 5 MB attachment limit.')
        filename=re.sub(r'[^A-Za-z0-9._-]','-',str(invoice.number))[:120]+'.pdf'
        notification=queue_notification(company=company,recipient=recipient,kind='invoice_sent',test=test,
            data={'name':customer.name,'no_action':True,'details':[('Business',profile.business_name),('Invoice',invoice.number),
                ('Invoice total',f'{invoice.currency} {invoice.total:.2f}'),('Outstanding',f'{invoice.currency} {invoice.balance_due:.2f}'),
                ('Due date',str(invoice.due_date))]},event_key=key,attachment_name=filename,attachment_content=pdf)
        if not notification:raise ValidationError('Transactional emails are disabled or the recipient is invalid.')
    notification.refresh_from_db()
    return notification
