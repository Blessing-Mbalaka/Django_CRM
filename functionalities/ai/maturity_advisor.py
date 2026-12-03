"""Company-scoped qualitative inputs and the authors' model, without added scoring."""
import hashlib
from django.db import transaction
from django.utils import timezone
from apps.ai.models import Agent, AgentSource, KnowledgeSource, KnowledgeChunk, MaturityProfile, BusinessProfile
from .company_data import require_company
from .intelligence.maturity import assess, FACTORS, STAGE_DESCRIPTIONS, SOURCE, SOURCE_URL

REFERENCES = [{'id':'L:churchill-lewis-1983','title':SOURCE,'url':SOURCE_URL,
    'full_text_url':'https://www.researchgate.net/publication/228315536_The_Five_Stages_of_Small_Business_Growth',
    'locator':'Stage I–V descriptions; Exhibit 3; Applying the Model',
    'note':'The article describes business stages through management, structure, systems, goals and owner involvement. It allows differing growth paths and mixed characteristics; it does not prescribe a numerical stage-classification formula.'}]
PROFILE_FIELDS = ['proposed_stage',*FACTORS,'rationale']


@transaction.atomic
def ensure_advisor(user):
    require_company(user,user.company_id)
    agent, _ = Agent.objects.get_or_create(company_id=user.company_id,name='Maturity Advisor', defaults={
        'function':'maturity','tools':['maturity','knowledge'],
        'objective':'Use only Churchill and Lewis (1983). Compare the company facts with the authors’ stage descriptions. Explain supporting and conflicting evidence, including Success disengagement versus growth. Any suggested fit must be explicitly tentative. Do not invent equations, numerical gates, scores or cutoffs. The owner-proposed stage is a hypothesis, not an assessed fact.'})
    ref = REFERENCES[0]
    text = SOURCE+'\n'+ref['note']+'\n'+'\n'.join(label+': '+description for label,description in STAGE_DESCRIPTIONS.values())+'\nSource: '+SOURCE_URL+'\nNo numerical maturity classifier is provided by this framework.'
    checksum = hashlib.sha256(text.encode()).hexdigest()
    source, created = KnowledgeSource.objects.get_or_create(company_id=user.company_id,checksum=checksum,kind='teaching_note',defaults={
        'title':'Churchill–Lewis (1983) — author model research note','author':'SME Studio summary of Churchill & Lewis',
        'source_url':SOURCE_URL,'license':'Original brief research summary; original article rights remain with its publisher.',
        'rights_confirmed':True,'status':'verified','cleaned_text':text,'uploaded_by':user,'reviewed_at':timezone.now(),
        'review_notes':'System-curated original summary checked against the publisher record and author-uploaded article, 2026-11-25. Not the full article; no company facts are verified by this note.',
        'cleaning_report':{'version':'churchill-lewis-1983','basis':'Curated short paraphrase of the original model; not an uploaded publisher PDF.'}})
    if created:
        KnowledgeChunk.objects.create(company_id=user.company_id,source=source,position=0,locator=ref['locator'],text=text)
    AgentSource.objects.get_or_create(company_id=user.company_id,agent=agent,source=source)
    return agent


def maturity_snapshot(user,company_id,financial=None,use_evidence=True):
    require_company(user,company_id)
    record = MaturityProfile.objects.filter(company_id=company_id).select_related('source').first()
    profile = {field:getattr(record,field) for field in PROFILE_FIELDS} if record else {}
    result = assess(profile=profile)
    business = BusinessProfile.objects.filter(company_id=company_id).first()
    result['known_company_context'] = {field:getattr(business,field) for field in ['legal_name','business_description','employee_count']} if business else {}
    if financial:
        observed = [row for row in financial.get('periods',[]) if row.get('complete_month') and row.get('revenue') is not None]
        result['recorded_financial_context'] = {'currency':financial['ledger_currency'],'latest_completed_month':observed[-1] if observed else None,
            'basis':'SME ledger context only. These amounts do not determine a maturity stage.'}
    source = record.source if record else None
    reviewed = bool(source and source.company_id==company_id and source.status=='verified' and source.rights_confirmed)
    result.update(references=REFERENCES,details_url='/ai/studio/maturity/',
        company_evidence={'source_id':source.pk if reviewed and use_evidence else None,'reviewed':reviewed and use_evidence,
            'basis':'Owner-declared narrative. A reviewed linked source is supporting material, not certification.'},
        profile_updated_at=record.updated_at.isoformat() if record else None)
    return result
