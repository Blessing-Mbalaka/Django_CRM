"""Company-owned Agent Studio records; financial truth stays in the SME ledger."""
from django.conf import settings
from django.db import models
from django.utils import timezone
from apps.companies.models import CompanyOwnedModel
from functionalities.ai.upload_storage import private_upload_storage, upload_name


class AIConfiguration(CompanyOwnedModel):
    provider = models.CharField(max_length=16, choices=[('local', 'Local evidence report'), ('ollama', 'Ollama'), ('gemini', 'Gemini')], default='ollama')
    model = models.CharField(max_length=100, blank=True, default='tinyllama:latest')
    embedding_model = models.CharField(max_length=100, blank=True)
    allow_local_fallback = models.BooleanField(default=False)
    encrypted_key = models.TextField(blank=True, editable=False)
    allow_cloud_data = models.BooleanField(default=False)
    web_enabled = models.BooleanField(default=False)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['company'], name='ai_configuration_company')]


class AllowedWebsite(CompanyOwnedModel):
    hostname = models.CharField(max_length=253)
    enabled = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['company', 'hostname'], name='ai_website_company_host')]
        ordering = ['hostname']


class KnowledgeSource(CompanyOwnedModel):
    access_tool = models.CharField(max_length=20, default='restricted', choices=[
        ('restricted', 'Company administrators only'), ('company', 'Shared company guidance'),
        ('accounting', 'Accounting access'), ('finance', 'Finance access'),
        ('billing', 'Invoicing access'), ('expenses', 'Expenses access'), ('payroll', 'Payroll access')])
    original_file = models.FileField(upload_to=upload_name, storage=private_upload_storage, blank=True)
    original_filename = models.CharField(max_length=255, blank=True)
    domain = models.ForeignKey('KnowledgeDomain', null=True, blank=True, on_delete=models.PROTECT, related_name='sources')
    title = models.CharField(max_length=250)
    kind = models.CharField(max_length=20, choices=[('textbook', 'Textbook'), ('procedure', 'Company procedure'), ('website', 'Website'), ('teaching_note', 'Teaching note')])
    author = models.CharField(max_length=180, blank=True)
    source_url = models.URLField(max_length=1000, blank=True)
    license = models.CharField(max_length=180)
    rights_confirmed = models.BooleanField(default=False)
    status = models.CharField(max_length=12, choices=[('indexing', 'Indexing'), ('failed', 'Ingestion failed'), ('pending', 'Pending review'), ('verified', 'Verified'), ('rejected', 'Rejected')], default='pending')
    cleaned_text = models.TextField()
    checksum = models.CharField(max_length=64)
    cleaning_report = models.JSONField(default=dict)
    review_notes = models.TextField(blank=True)
    uploaded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name='ai_uploaded_sources')
    reviewed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, null=True, blank=True, related_name='ai_reviewed_sources')
    reviewed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']


class KnowledgeChunk(CompanyOwnedModel):
    embedding = models.JSONField(default=list, blank=True)
    embedding_model = models.CharField(max_length=100, blank=True)
    source = models.ForeignKey(KnowledgeSource, on_delete=models.CASCADE, related_name='chunks')
    locator = models.CharField(max_length=100)
    text = models.TextField()
    position = models.PositiveIntegerField()

    class Meta:
        ordering = ['source_id', 'position']
        constraints = [models.UniqueConstraint(fields=['source', 'position'], name='ai_chunk_source_position')]


class Agent(CompanyOwnedModel):
    name = models.CharField(max_length=120)
    objective = models.TextField()
    function = models.CharField(max_length=80, default='strategy')
    tools = models.JSONField(default=list)
    sources = models.ManyToManyField(KnowledgeSource, through='AgentSource')
    enabled = models.BooleanField(default=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['name', 'id']
        constraints = [models.UniqueConstraint(fields=['company', 'name'], name='ai_agent_company_name')]


class AgentSource(CompanyOwnedModel):
    agent = models.ForeignKey(Agent, on_delete=models.CASCADE)
    source = models.ForeignKey(KnowledgeSource, on_delete=models.CASCADE)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['agent', 'source'], name='ai_agent_source_unique')]


class AgentWorkflow(CompanyOwnedModel):
    name = models.CharField(max_length=120)
    enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ['name', 'id']
        constraints = [models.UniqueConstraint(fields=['company', 'name'], name='ai_workflow_company_name')]


class WorkflowStep(CompanyOwnedModel):
    workflow = models.ForeignKey(AgentWorkflow, on_delete=models.CASCADE, related_name='steps')
    agent = models.ForeignKey(Agent, on_delete=models.PROTECT)
    position = models.PositiveSmallIntegerField()

    class Meta:
        ordering = ['position']
        constraints = [models.UniqueConstraint(fields=['workflow', 'position'], name='ai_workflow_step_position')]


class MaturityEvidence(CompanyOwnedModel):
    indicator = models.CharField(max_length=40)
    score = models.PositiveSmallIntegerField()
    source = models.ForeignKey(KnowledgeSource, on_delete=models.PROTECT)
    rationale = models.TextField()
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['company', 'indicator'], name='ai_maturity_company_indicator'), models.CheckConstraint(condition=models.Q(score__lte=4), name='ai_maturity_score_range')]


class MaturityProfile(CompanyOwnedModel):
    """Qualitative facts for the authors' framework; no maturity scores."""
    proposed_stage = models.CharField(max_length=30, blank=True, choices=[('','Not sure'),('existence','Existence'),('survival','Survival'),
        ('success_disengagement','Success — disengagement'),('success_growth','Success — growth'),('take_off','Take-off'),('resource_maturity','Resource maturity')])
    management_style = models.TextField(blank=True)
    organization = models.TextField(blank=True)
    formal_systems = models.TextField(blank=True)
    strategic_goals = models.TextField(blank=True)
    owner_involvement = models.TextField(blank=True)
    customer_position = models.TextField(blank=True)
    cash_position = models.TextField(blank=True)
    rationale = models.TextField(blank=True)
    source = models.ForeignKey(KnowledgeSource,on_delete=models.PROTECT,null=True,blank=True)
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['company'], name='ai_maturity_profile_company')]


class AgentRun(CompanyOwnedModel):
    agent = models.ForeignKey(Agent, on_delete=models.PROTECT, null=True)
    workflow = models.ForeignKey(AgentWorkflow, on_delete=models.PROTECT, null=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    request_key = models.UUIDField()
    question = models.TextField()
    request_options = models.JSONField(default=dict)
    status = models.CharField(max_length=12, default='running', choices=[('running', 'Running'), ('completed', 'Completed'), ('failed', 'Failed')])
    progress = models.PositiveSmallIntegerField(default=0)
    events = models.JSONField(default=list)
    result = models.JSONField(default=dict)
    error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    finished_at = models.DateTimeField(null=True)

    class Meta:
        ordering = ['-created_at', '-id']
        constraints = [models.UniqueConstraint(fields=['company', 'requested_by', 'request_key'], name='ai_run_company_user_key')]


class BusinessProfile(CompanyOwnedModel):
    legal_name = models.CharField(max_length=200, blank=True)
    registration_number = models.CharField(max_length=80, blank=True)
    entity_type = models.CharField(max_length=30, default='unknown', choices=[('unknown', 'Unknown'), ('private_company', 'Private company'), ('close_corporation', 'Close corporation'), ('sole_trader', 'Sole trader'), ('partnership', 'Partnership'), ('nonprofit', 'Non-profit'), ('cooperative', 'Co-operative'), ('other', 'Other')])
    country = models.CharField(max_length=2, default='ZA')
    incorporation_date = models.DateField(null=True, blank=True)
    financial_year_end = models.DateField(null=True, blank=True, help_text='Most recent completed financial year end')
    employee_count = models.PositiveIntegerField(null=True, blank=True)
    employees_24h_month = models.BooleanField(null=True, blank=True)
    processes_personal_data = models.BooleanField(null=True, blank=True)
    vat_registered = models.BooleanField(null=True, blank=True)
    business_description = models.TextField(blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['company'], name='ai_business_profile_company')]


class TurnoverDeclaration(CompanyOwnedModel):
    period_start = models.DateField()
    period_end = models.DateField()
    annual_turnover = models.DecimalField(max_digits=18, decimal_places=2)
    currency = models.CharField(max_length=3, default='ZAR')
    taxable_supplies_12m = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    expected_taxable_supplies_12m = models.DecimalField(max_digits=18, decimal_places=2, null=True, blank=True)
    evidence = models.ForeignKey(KnowledgeSource, null=True, blank=True, on_delete=models.PROTECT)
    notes = models.TextField(blank=True)
    declared_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-period_end', '-id']
        constraints = [models.UniqueConstraint(fields=['company', 'period_start', 'period_end', 'currency'], name='ai_turnover_company_period'), models.CheckConstraint(condition=models.Q(annual_turnover__gte=0), name='ai_turnover_nonnegative')]


class BusinessDataRevision(CompanyOwnedModel):
    record_type = models.CharField(max_length=30)
    record_id = models.PositiveBigIntegerField()
    before = models.JSONField(default=dict)
    after = models.JSONField(default=dict)
    changed_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at', '-id']


class ComplianceRule(models.Model):
    """Shared, curated public references; never contains company facts."""
    code = models.SlugField(max_length=60, unique=True)
    title = models.CharField(max_length=200)
    jurisdiction = models.CharField(max_length=2, default='ZA')
    summary = models.TextField()
    source_url = models.URLField(max_length=1000)
    source_checked_on = models.DateField()
    review_due_on = models.DateField()
    effective_from = models.DateField()
    version = models.CharField(max_length=30)
    parameters = models.JSONField(default=dict)
    enabled = models.BooleanField(default=True)

    class Meta:
        ordering = ['code']


class ComplianceRecord(CompanyOwnedModel):
    rule = models.ForeignKey(ComplianceRule, on_delete=models.PROTECT)
    period_end = models.DateField(null=True, blank=True)
    status = models.CharField(max_length=20, choices=[('open', 'Open'), ('in_progress', 'In progress'), ('submitted', 'Submitted; not verified'), ('evidenced', 'Evidence reviewed')], default='open')
    due_date = models.DateField(null=True, blank=True, help_text='Owner-confirmed due date, not an automatically certified deadline')
    evidence = models.ForeignKey(KnowledgeSource, null=True, blank=True, on_delete=models.PROTECT)
    notes = models.TextField(blank=True)
    updated_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=['company', 'rule'], name='ai_compliance_company_rule')]


class KnowledgeDomain(CompanyOwnedModel):
    name = models.CharField(max_length=100)
    color = models.CharField(max_length=7, default='#17594d')

    class Meta:
        ordering = ['name']
        constraints = [models.UniqueConstraint(fields=['company', 'name'], name='ai_domain_company_name')]


class AIJob(CompanyOwnedModel):
    upload = models.FileField(storage=private_upload_storage, upload_to=upload_name, blank=True)
    request_key = models.UUIDField(null=True)
    input_digest = models.CharField(max_length=64, blank=True)
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    kind = models.CharField(max_length=20)
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=12, default='queued')
    attempts = models.PositiveSmallIntegerField(default=0)
    available_at = models.DateTimeField(default=timezone.now)
    lease_until = models.DateTimeField(null=True)
    lease_token = models.UUIDField(null=True)
    result = models.JSONField(default=dict)
    error = models.CharField(max_length=300, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['created_at', 'id']
        indexes = [models.Index(fields=['status', 'available_at'])]
        constraints = [models.UniqueConstraint(fields=['company', 'requested_by', 'request_key'], name='ai_job_request_key')]


class PageBot(CompanyOwnedModel):
    """Additional page assistants; existing Agent/Workflow records are unchanged."""
    page = models.SlugField(max_length=50, default='general')
    name = models.CharField(max_length=100, default='SME Bot')
    enabled = models.BooleanField(default=True)
    greeting = models.CharField(max_length=300, default='Hello! What would you like to understand about your business?')
    instructions = models.TextField(blank=True)
    capabilities = models.JSONField(default=list)
    agent = models.ForeignKey(Agent, on_delete=models.SET_NULL, null=True, blank=True)
    model = models.CharField(max_length=100, default='tinyllama:latest')
    generate_explanation = models.BooleanField(default=True)
    retrieval_limit = models.PositiveSmallIntegerField(default=5)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['page']
        constraints = [models.UniqueConstraint(fields=['company', 'page'], name='ai_page_bot_company_page')]


class BotConversation(CompanyOwnedModel):
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    page = models.SlugField(max_length=50)
    title = models.CharField(max_length=120)
    pending_job = models.ForeignKey(AIJob, null=True, blank=True, on_delete=models.SET_NULL)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-updated_at', '-id']


class BotMessage(CompanyOwnedModel):
    conversation = models.ForeignKey(BotConversation, on_delete=models.CASCADE, related_name='messages')
    question = models.TextField()
    page_path = models.CharField(max_length=500)
    job = models.OneToOneField(AIJob, on_delete=models.PROTECT)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['created_at', 'id']
