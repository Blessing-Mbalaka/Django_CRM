"""Versioned, sector-neutral capability self-assessment. No model calls.

These are product screening rules, not a validated industry benchmark. Freeze v1
labels/thresholds so a saved snapshot remains interpretable when v2 is introduced.
"""
import hashlib
import json
import uuid
from django.core.exceptions import ValidationError
from django.db import transaction
from .models import Diagnostic, DiagnosticSubmission

SLUG = 'business-capability-v1'
CATEGORIES = [
    ('customers', 'Customers & market', [
        ('customer-needs', 'We can name our target customers and describe their needs using actual enquiries, interviews or sales.'),
        ('customer-feedback', 'We record customer feedback or complaints and use it to improve our offer.'),
        ('sales-pipeline', 'We keep a record of enquiries, follow-ups and repeat customers, even if the owner does this alone.')]),
    ('finance', 'Financial control', [
        ('cash-records', 'We keep up-to-date records of business income, spending and amounts owed.'),
        ('cash-planning', 'We plan upcoming cash needs and compare expected cash with actual cash regularly.'),
        ('cost-pricing', 'We know the main costs of delivering our product or service and use them when setting prices.')]),
    ('operations', 'Operations & quality', [
        ('delivery-process', 'We have a repeatable way to deliver work, with clear responsibilities, even for a one-person business.'),
        ('quality-checks', 'We check quality and delivery times and keep records of problems and fixes.'),
        ('continuity', 'We have a practical plan for key disruptions such as supplier delays, equipment failure or owner absence.')]),
    ('people', 'People & capability', [
        ('roles', 'The owner and anyone supporting the business know their responsibilities and decision limits.'),
        ('skills', 'We identify the skills needed to run the business and plan learning or outside support for gaps.'),
        ('capacity', 'We review workload and available time before accepting work and track whether we can deliver.')]),
    ('digital', 'Digital practices & information', [
        ('digital-records', 'We use an organised system for customer, work and financial records, with a consistent filing method.'),
        ('access-backups', 'We control access to business information and test recovery of important records from backups.'),
        ('digital-improvement', 'We choose digital tools for a clear business purpose and review whether they save time or improve service.')]),
    ('governance', 'Planning & governance', [
        ('goals-review', 'We set practical business goals and regularly review progress using recorded measures.'),
        ('obligations', 'We identify the registrations, agreements and obligations that apply to our activities and track important dates.'),
        ('risk-decisions', 'We record important risks and decisions and follow up agreed actions.')]),
]
OPTIONS = [
    {'value':'0','label':'Not yet in place'},
    {'value':'25','label':'Informal or occasional; little recorded evidence'},
    {'value':'50','label':'Defined and used, with some records'},
    {'value':'75','label':'Used consistently, with records checked regularly'},
    {'value':'100','label':'Measured, reviewed and improved using evidence'},
    {'value':'unknown','label':"I don't know yet / cannot assess this"},
]


def questionnaire():
    return {'slug': SLUG, 'version': 1, 'title': 'Business capability diagnostic',
        'notice': 'A self-reported capability snapshot, not a verified rating, compliance decision or funding eligibility assessment. Apply each statement to your current scale, including owner-only businesses.',
        'questions': [{'code': code, 'category': key, 'category_label': name, 'prompt': prompt, 'options': OPTIONS}
            for key, name, questions in CATEGORIES for code, prompt in questions]}


def save_assessment(user, answers, request_key):
    try:
        key = uuid.UUID(str(request_key))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError('Supply a valid request key before saving.') from exc
    questions = questionnaire()['questions']
    codes = {question['code'] for question in questions}
    if not isinstance(answers, dict) or set(answers) != codes:
        raise ValidationError('Answer all 18 questions before saving.')
    values = {str(option['value']): option['label'] for option in OPTIONS}
    if any(str(value) not in values for value in answers.values()):
        raise ValidationError('Choose one of the supplied answers for each question.')
    normalised = {code: str(value) for code, value in answers.items()}
    digest = hashlib.sha256(json.dumps(normalised, sort_keys=True).encode()).hexdigest()
    snapshot_questions = [{**{key:value for key,value in question.items() if key != 'options'}, 'answer': normalised[question['code']], 'answer_label': values[normalised[question['code']]]} for question in questions]
    category_scores, coverage = {}, {}
    for category, _, _ in CATEGORIES:
        selected = [row['answer'] for row in snapshot_questions if row['category'] == category]
        known = [int(value) for value in selected if value != 'unknown']
        category_scores[category] = round(sum(known)/len(known), 2) if known else None
        coverage[category] = round(len(known)/len(selected)*100)
    known_scores = [value for value in category_scores.values() if value is not None]
    total = round(sum(known_scores)/len(known_scores), 2) if known_scores else 0
    answered = sum(value != 'unknown' for value in normalised.values())
    complete = answered >= 13 and all(value >= 34 for value in coverage.values())
    bands = [(20, 'Getting started'), (40, 'Building foundations'), (60, 'Establishing practices'), (80, 'Managing consistently'), (101, 'Reviewing and improving')]
    stage = next(label for upper, label in bands if total < upper) if complete else 'More information needed'
    snapshot = {'framework':SLUG, 'version':1, 'input_digest':digest, 'questions':snapshot_questions,
        'category_scores':category_scores, 'coverage_by_category':coverage, 'known_answers':answered,
        'total_questions':len(questions), 'stage':stage, 'total_score':total,
        'notice':questionnaire()['notice'], 'bot_integration':'saved_answers_available',
        'method':'Equal category weighting over known answers; unknown answers reduce evidence coverage. At least 13 known answers and at least two known answers in every category are required for a stage.'}
    with transaction.atomic():
        from apps.companies.models import Company
        Company.objects.select_for_update().get(pk=user.company_id)
        diagnostic, _ = Diagnostic.objects.get_or_create(slug=SLUG, defaults={'title':'Business capability diagnostic', 'version':1, 'is_published':False})
        submission, created = DiagnosticSubmission.objects.get_or_create(company_id=user.company_id, user=user, request_key=key,
            defaults={'diagnostic':diagnostic, 'diagnostic_version':1, 'answers':normalised, 'category_scores':category_scores,
                'recommendations':[], 'total_score':total, 'assessment_snapshot':snapshot})
        if not created and submission.assessment_snapshot.get('input_digest') != digest:
            raise ValidationError('This request key has already saved different answers. Start a new assessment.')
    return submission, created
