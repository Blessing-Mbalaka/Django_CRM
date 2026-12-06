"""Branded multipart email through Django's centrally configured SMTP backend."""
from email.utils import formataddr, parseaddr, make_msgid
from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.html import strip_tags


def company_sender(company):
    address = parseaddr(settings.DEFAULT_FROM_EMAIL)[1]
    name = company.name.replace('\r',' ').replace('\n',' ')
    return formataddr((name,address))


def send_company_email(*, company, recipient, subject, body, html_body='', attachments=(), wrap_html=True):
    if not company.is_active:
        raise ValueError('Email cannot be sent for a deactivated company.')
    context = {'company':company,'subject':subject,'body':body,'html_body':html_body}
    email = EmailMultiAlternatives(subject=subject.replace('\r',' ').replace('\n',' '),
        body=body or strip_tags(html_body),from_email=company_sender(company),to=[recipient],headers={'Message-ID':make_msgid()})
    if html_body or wrap_html:
        email.attach_alternative(render_to_string('companies/emails/message.html',context) if wrap_html else html_body,'text/html')
    for filename, content, mimetype in attachments:
        email.attach(filename, content, mimetype)
    return email, email.send(fail_silently=False)
