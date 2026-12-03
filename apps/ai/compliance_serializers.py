from django.db import transaction
from django.utils import timezone
from rest_framework import serializers
from functionalities.ai.compliance import public_values, record_revision
from .models import BusinessProfile, TurnoverDeclaration, ComplianceRule, ComplianceRecord, KnowledgeSource, BusinessDataRevision


PROFILE_FIELDS = ['legal_name', 'registration_number', 'entity_type', 'country', 'incorporation_date', 'financial_year_end', 'employee_count',
    'employees_24h_month', 'processes_personal_data', 'vat_registered', 'business_description']


class ProfileSerializer(serializers.ModelSerializer):
    business_description = serializers.CharField(max_length=6000, required=False, allow_blank=True)

    class Meta:
        model = BusinessProfile
        fields = ['id', *PROFILE_FIELDS, 'updated_at']
        read_only_fields = ['id', 'updated_at']
        validators = []

    def validate_country(self, value):
        if len(value) != 2 or not value.isalpha():
            raise serializers.ValidationError('Use a two-letter country code, for example ZA.')
        return value.upper()

    def validate(self, values):
        for field in ['incorporation_date', 'financial_year_end']:
            if values.get(field) and values[field] > timezone.localdate():
                raise serializers.ValidationError({field: 'Use an actual date on or before today.'})
        employee_count = values.get('employee_count', getattr(self.instance, 'employee_count', None))
        hours = values.get('employees_24h_month', getattr(self.instance, 'employees_24h_month', None))
        if employee_count == 0 and hours is True:
            raise serializers.ValidationError('Zero employees conflicts with employees working at least 24 hours per month.')
        return values

    @transaction.atomic
    def update(self, instance, validated_data):
        before = public_values(instance, PROFILE_FIELDS)
        instance = super().update(instance, validated_data)
        record_revision(self.context['request'].user, instance, before, public_values(instance, PROFILE_FIELDS))
        return instance


class DeclarationSerializer(serializers.ModelSerializer):
    annual_turnover = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=0)
    taxable_supplies_12m = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=0, allow_null=True, required=False)
    expected_taxable_supplies_12m = serializers.DecimalField(max_digits=18, decimal_places=2, min_value=0, allow_null=True, required=False)
    evidence_id = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    notes = serializers.CharField(max_length=4000, allow_blank=True, required=False)

    class Meta:
        model = TurnoverDeclaration
        fields = ['id', 'period_start', 'period_end', 'annual_turnover', 'currency', 'taxable_supplies_12m', 'expected_taxable_supplies_12m', 'evidence_id', 'notes', 'updated_at']
        read_only_fields = ['id', 'updated_at']
        validators = []

    def validate_evidence_id(self, value):
        if value is not None and not KnowledgeSource.objects.filter(company_id=self.context['request'].user.company_id, pk=value).exists():
            raise serializers.ValidationError('Evidence must belong to your company.')
        return value

    def validate_currency(self, value):
        if len(value) != 3 or not value.isalpha():
            raise serializers.ValidationError('Use a three-letter currency code.')
        return value.upper()

    def validate(self, values):
        start = values.get('period_start', getattr(self.instance, 'period_start', None))
        end = values.get('period_end', getattr(self.instance, 'period_end', None))
        if not start or not end or not 364 <= (end - start).days <= 366 or end > timezone.localdate():
            raise serializers.ValidationError('Use a completed 12-month reporting period with an end date on or before today.')
        company_id = self.context['request'].user.company_id
        currency = values.get('currency', getattr(self.instance, 'currency', 'ZAR'))
        query = TurnoverDeclaration.objects.filter(company_id=company_id, period_start=start, period_end=end, currency=currency)
        if self.instance:
            query = query.exclude(pk=self.instance.pk)
        if query.exists():
            raise serializers.ValidationError('This period and currency already exist; update that declaration.')
        return values

    @transaction.atomic
    def create(self, validated_data):
        record = super().create(validated_data)
        record_revision(self.context['request'].user, record, {}, self.snapshot(record))
        return record

    @transaction.atomic
    def update(self, instance, validated_data):
        before = self.snapshot(instance)
        instance = super().update(instance, validated_data)
        record_revision(self.context['request'].user, instance, before, self.snapshot(instance))
        return instance

    @staticmethod
    def snapshot(record):
        return public_values(record, ['period_start', 'period_end', 'annual_turnover', 'currency', 'taxable_supplies_12m', 'expected_taxable_supplies_12m', 'evidence_id', 'notes'])


class ComplianceRuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = ComplianceRule
        fields = ['id', 'code', 'title', 'jurisdiction', 'summary', 'source_url', 'source_checked_on', 'review_due_on', 'effective_from', 'version', 'parameters']


class ComplianceRecordSerializer(serializers.ModelSerializer):
    rule_id = serializers.IntegerField(min_value=1)
    evidence_id = serializers.IntegerField(min_value=1, allow_null=True, required=False)
    notes = serializers.CharField(max_length=4000, allow_blank=True, required=False)

    class Meta:
        model = ComplianceRecord
        fields = ['id', 'rule_id', 'period_end', 'status', 'due_date', 'evidence_id', 'notes', 'updated_at']
        read_only_fields = ['id', 'updated_at']
        validators = []

    def validate_rule_id(self, value):
        if not ComplianceRule.objects.filter(pk=value, enabled=True).exists():
            raise serializers.ValidationError('Select an active compliance rule.')
        query = ComplianceRecord.objects.filter(company_id=self.context['request'].user.company_id, rule_id=value)
        if self.instance:
            query = query.exclude(pk=self.instance.pk)
        if query.exists():
            raise serializers.ValidationError('A tracking record already exists for this rule; edit it.')
        return value

    def validate_evidence_id(self, value):
        if value is not None and not KnowledgeSource.objects.filter(company_id=self.context['request'].user.company_id, pk=value).exists():
            raise serializers.ValidationError('Evidence must belong to your company.')
        return value

    def validate(self, values):
        record_status = values.get('status', getattr(self.instance, 'status', 'open'))
        evidence_id = values.get('evidence_id', getattr(self.instance, 'evidence_id', None))
        if record_status == 'evidenced' and not KnowledgeSource.objects.filter(company_id=self.context['request'].user.company_id, pk=evidence_id, status='verified', rights_confirmed=True).exists():
            raise serializers.ValidationError('Evidence reviewed requires a verified company source. A declaration alone does not demonstrate compliance.')
        return values

    @transaction.atomic
    def create(self, validated_data):
        record = super().create(validated_data)
        record_revision(self.context['request'].user, record, {}, self.snapshot(record))
        return record

    @transaction.atomic
    def update(self, instance, validated_data):
        before = self.snapshot(instance)
        record = super().update(instance, validated_data)
        record_revision(self.context['request'].user, record, before, self.snapshot(record))
        return record

    @staticmethod
    def snapshot(record):
        return public_values(record, ['rule_id', 'period_end', 'status', 'due_date', 'evidence_id', 'notes'])


class RevisionSerializer(serializers.ModelSerializer):
    class Meta:
        model = BusinessDataRevision
        fields = ['id', 'record_type', 'record_id', 'before', 'after', 'created_at', 'changed_by_id']
