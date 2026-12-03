"""Shared SME registry; company ownership controls business-entry updates only."""
from django.conf import settings
from django.db import models


class BusinessListing(models.Model):
    company = models.ForeignKey('companies.Company',null=True,blank=True,on_delete=models.PROTECT)
    source_key = models.CharField(max_length=100,null=True,blank=True,unique=True)
    fingerprint = models.CharField(max_length=64,db_index=True)
    entry_type = models.CharField(max_length=20,default='seed',choices=[('seed','Preloaded CSV'),('import','Admin CSV import'),('registration','Business registration')])
    gps_accuracy_m = models.FloatField(null=True,blank=True)
    name = models.CharField(max_length=500)
    latitude = models.FloatField()
    longitude = models.FloatField()
    location = models.TextField(blank=True)
    precision = models.CharField(max_length=100,blank=True)
    match_distance_m = models.CharField(max_length=100,blank=True)
    province = models.CharField(max_length=100,db_index=True)
    service = models.CharField(max_length=200,db_index=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL,null=True,blank=True,on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['province','name','id']
        constraints = [models.UniqueConstraint(fields=['company','fingerprint'],name='find_smes_company_identity'),
            models.UniqueConstraint(fields=['company'],condition=models.Q(entry_type='registration'),name='find_smes_company_registration')]
