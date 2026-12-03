from django.core.exceptions import ValidationError
from django.db import models

from .tenancy import CompanyManager, current_company_id, owned_company_id, validate_company_links


class Company(models.Model):
    name = models.CharField(max_length=200)
    slug = models.SlugField(max_length=60, unique=True, verbose_name='Company code')
    email = models.EmailField(blank=True)
    industry = models.CharField(max_length=120,blank=True)
    years_of_operation = models.PositiveIntegerField(null=True, blank=True)
    interests = models.TextField(blank=True, default='')
    location = models.CharField(max_length=200, blank=True, default='')
    latitude = models.FloatField(null=True, blank=True)
    longitude = models.FloatField(null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_original = models.BooleanField(default=False, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name_plural = 'Companies'

    def save(self, *args, **kwargs):
        from django.db import transaction
        with transaction.atomic():
            previous = type(self).objects.select_for_update().filter(pk=self.pk).first() if self.pk else None
            writes_access = kwargs.get('update_fields') is None or 'is_active' in kwargs['update_fields']
            result = super().save(*args, **kwargs)
            if writes_access and previous and previous.is_active and not self.is_active:
                from apps.accounts.models import User
                from rest_framework.authtoken.models import Token
                User.all_companies.filter(company=self).update(session_version=models.F('session_version') + 1)
                Token.objects.filter(user__company=self).delete()
            return result

    def __str__(self):
        return self.name


class CompanyOwnedModel(models.Model):
    company = models.ForeignKey(Company, on_delete=models.PROTECT, default=owned_company_id, editable=False)
    objects = CompanyManager()
    all_companies = models.Manager()

    class Meta:
        abstract = True

    def validate_company(self):
        current = current_company_id()
        if current and self.company_id != current:
            raise ValidationError({'company': 'This record belongs to another company.'})
        if self.pk and not self._state.adding:
            stored = type(self)._base_manager.filter(pk=self.pk).values_list('company_id', flat=True).first()
            if stored and stored != self.company_id:
                raise ValidationError({'company': 'Company ownership cannot be changed.'})
        validate_company_links(type(self), self.company_id, {
            field.attname: getattr(self, field.attname) for field in self._meta.concrete_fields if field.is_relation
        })

    def save(self, *args, **kwargs):
        self.validate_company()
        return super().save(*args, **kwargs)


class CompanyIntegration(CompanyOwnedModel):
    provider = models.CharField(max_length=30)
    is_enabled = models.BooleanField(default=True)
    encrypted_settings = models.TextField(blank=True, editable=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['company', 'provider'], name='companies_unique_integration')]

    def __str__(self):
        return f'{self.company_id}: {self.provider}'


class EmailNotification(CompanyOwnedModel):
    event_key = models.CharField(max_length=180)
    kind = models.CharField(max_length=40)
    recipient = models.EmailField()
    subject = models.CharField(max_length=400)
    attachment_name = models.CharField(max_length=160, blank=True)
    attachment_content = models.BinaryField(null=True, blank=True, editable=False)
    text_body = models.TextField()
    html_body = models.TextField()
    status = models.CharField(max_length=12,default='pending',choices=[('pending','Pending'),('processing','Processing'),('sent','SMTP accepted'),('failed','Failed'),('cancelled','Cancelled')])
    attempts = models.PositiveSmallIntegerField(default=0)
    last_error = models.CharField(max_length=200,blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    sent_at = models.DateTimeField(null=True,blank=True)
    expires_at = models.DateTimeField(null=True,blank=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['company','event_key'],name='companies_unique_email_event')]
