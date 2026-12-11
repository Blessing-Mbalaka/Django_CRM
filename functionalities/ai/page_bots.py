"""Read-only page assistants on the existing company queue and retrieval engine.

Models never receive database credentials, SQL execution, or arbitrary tool access.
Every adapter checks current company and workspace permissions before reading.
"""
import hashlib
import json
from types import SimpleNamespace
from urllib.parse import urlsplit

from django.apps import apps
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.db.models import Count, Q
from django.db.models import TextField, Value
from django.db.models.functions import Concat
from django.urls import resolve, Resolver404
from django.utils import timezone

from apps.accounts.access_policy import can_access_app
from apps.ai.models import (PageBot, BotConversation, BotMessage, AIJob,
                            BusinessProfile, KnowledgeChunk, AgentSource)
from .company_data import require_company, financial_snapshot
from .intelligence.ranking import bm25
from .search_policy import rank_all_chunks

CAPABILITIES = ['profile', 'knowledge', 'financial', 'operations', 'funding', 'products']
PAGES = ['general', 'funding', 'accounting', 'finance', 'billing', 'expenses',
         'tasks', 'products', 'inventory', 'sales', 'purchasing', 'marketing',
         'clients', 'documents', 'payroll', 'analytics', 'academy', 'find_smes',
         'communication', 'engagements', 'alerts', 'centres', 'staff', 'ai']
FINANCIAL_MODULES = ['accounting', 'billing', 'expenses', 'finance']

# Explicit business fields; no credentials, session tokens or arbitrary ORM calls.
PAGE_RECORDS = {
    'clients': ('Client', ['name', 'sector', 'notes']),
    'engagements': ('Engagement', ['title', 'status', 'notes']),
    'marketing': ('MarketingCampaign', ['name', 'objective', 'product_service', 'target_audience', 'target_location', 'status']),
    'documents': ('Document', ['title', 'classification']),
    'communication': ('CommunicationLog', ['contact_type', 'summary']),
    'alerts': ('Alert', ['title', 'description', 'severity']),
    'centres': ('Centre', ['name', 'description']),
}


def workspace_records(user, page):
    model_name, fields = PAGE_RECORDS[page]
    rows = apps.get_model(page, model_name).objects.filter(company_id=user.company_id)
    if page == 'documents':
        rows = rows.filter(library__owner=user, library__company_id=user.company_id, deleted_at__isnull=True)
    if page in ('clients', 'engagements') and not (user.is_superuser or user.role in ('admin', 'dean', 'director')):
        rows = rows.filter(Q(lead_owner=user) | Q(visibility='shared'))
    if page == 'communication':
        rows = rows.filter(engagement__company_id=user.company_id)
        if not (user.is_superuser or user.role in ('admin', 'dean', 'director')):
            rows = rows.filter(Q(logged_by=user) | Q(engagement__visibility='shared'))
    return rows, fields


def page_context(user, path):
    require_company(user, user.company_id)
    parsed = urlsplit(path)
    if parsed.scheme or parsed.netloc or not path.startswith('/') or path.startswith('//'):
        raise ValueError('Choose a page inside this application.')
    try:
        match = resolve(parsed.path)
    except Resolver404:
        raise ValueError('This application page does not exist.')
    safe_account = match.app_name == 'accounts' and match.url_name in ('profile', 'company_users', 'user_tool_access', 'company_plan_access', 'company_integrations', 'platform_users', 'platform_companies')
    if parsed.path.startswith(('/api/', '/admin/')) or (parsed.path.startswith('/accounts/') and not safe_account):
        raise ValueError('Choose a business workspace page.')
    page = match.app_name or 'general'
    if page == 'academy' and 'funding' in (match.url_name or ''):
        page = 'funding'
    if not can_access_app(user, match.app_name or 'core'):
        raise PermissionDenied('Access to this workspace is required.')
    return page if page in PAGES else 'general'


def configuration(user, page):
    bot = PageBot.objects.filter(company_id=user.company_id, page=page).first()
    bot = bot or PageBot.objects.filter(company_id=user.company_id, page='general').first()
    return bot or PageBot(company_id=user.company_id, page='general', capabilities=CAPABILITIES)


def require_bot(user, page, path):
    if not can_access_app(user, 'bot'):
        raise PermissionDenied('AI access is required to use SME Bot.')
    if page_context(user, path) != page:
        raise ValueError('The conversation belongs to another workspace.')
    bot = configuration(user, page)
    if not bot.enabled or (bot.agent_id and (bot.agent.company_id != user.company_id or not bot.agent.enabled)):
        raise ValueError('This page assistant is disabled. Ask your administrator to configure it.')
    return bot


def accessible_result(user, result):
    """Recheck access on history reads, including changed source/agent policy."""
    if any(not can_access_app(user, module) for module in result.get('access_modules', [])):
        return {'answer': 'Access to records used in this answer has changed. Start a new question with your current permissions.', 'sources': [], 'access_changed': True}
    source_ids = result.get('knowledge_source_ids', [])
    task_ids = [int(s['id'].rsplit(':', 1)[1]) for s in result.get('sources', []) if s.get('id', '').startswith('B:task:')]
    for page in PAGE_RECORDS:
        ids = [int(s['id'].rsplit(':', 1)[1]) for s in result.get('sources', []) if s.get('id', '').startswith('P:' + page + ':')]
        if ids and workspace_records(user, page)[0].filter(pk__in=ids).count() != len(set(ids)):
            return {'answer': 'Access to a supporting business record has changed. Ask again using current records.', 'sources': [], 'access_changed': True}
    if task_ids:
        from functionalities.tasks.queries import accessible_tasks
        if accessible_tasks(user).filter(company_id=user.company_id, pk__in=task_ids).count() != len(set(task_ids)):
            return {'answer': 'Your access to a task used in this answer has changed. Ask again with your current records.', 'sources': [], 'access_changed': True}
    if source_ids:
        from apps.ai.models import KnowledgeSource
        from .data_access import source_queryset
        allowed = source_queryset(user, for_bot=True).filter(pk__in=source_ids,
            status='verified', rights_confirmed=True).exclude(kind='website').count()
        if allowed != len(set(source_ids)):
            return {'answer': 'A source used in this answer is no longer approved. Ask again to retrieve current evidence.', 'sources': [], 'access_changed': True}
    from .data_access import safe_sources
    if len(safe_sources(result.get('sources', []))) != len(result.get('sources', [])):
        return {'answer': 'This answer contains restricted personal information and is unavailable in SME Bot.', 'sources': [], 'access_changed': True}
    page = result.get('page', 'general')
    bot = configuration(user, page)
    fingerprint = policy_digest(bot)
    if result.get('policy_digest') and result['policy_digest'] != fingerprint:
        return {'answer': 'The assistant configuration has changed. Ask again using its current data policy.', 'sources': [], 'access_changed': True}
    return result


def policy_digest(bot):
    source_ids = list(AgentSource.objects.filter(company_id=bot.company_id, agent_id=bot.agent_id)
                      .order_by('source_id').values_list('source_id', flat=True)) if bot.agent_id else []
    return hashlib.sha256(json.dumps([bot.enabled, bot.capabilities, bot.agent_id,
        bot.agent.enabled if bot.agent_id else None, source_ids], sort_keys=True).encode()).hexdigest()


def submit(user, path, question, request_key, conversation_id=None):
    page = page_context(user, path)
    require_bot(user, page, path)
    payload = {'path': urlsplit(path).path, 'page': page, 'question': question,
               'conversation_id': conversation_id}
    digest = hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()
    with transaction.atomic():
        old = AIJob.objects.filter(company_id=user.company_id, requested_by=user, request_key=request_key).first()
        if old:
            if old.kind != 'page_bot' or old.input_digest != digest:
                raise ValueError('This request key has already been used with different inputs.')
            return BotMessage.objects.get(company_id=user.company_id, job=old)
        if conversation_id:
            conversation = BotConversation.objects.select_for_update().filter(company_id=user.company_id,
                requested_by=user, pk=conversation_id, page=page).first()
            if not conversation:
                raise ValueError('This conversation is unavailable for this page and user.')
            if conversation.pending_job_id and AIJob.objects.filter(pk=conversation.pending_job_id,
                    company_id=user.company_id).exclude(status__in=['completed', 'failed']).exists():
                raise ValueError('This conversation is still thinking. Wait for its answer before a follow-up.')
        else:
            conversation = BotConversation.objects.create(company_id=user.company_id,
                requested_by=user, page=page, title=question[:120])
        job = AIJob.objects.create(company_id=user.company_id, requested_by=user, kind='page_bot',
            request_key=request_key, input_digest=digest, payload={**payload, 'conversation_id': conversation.pk, 'request_key': str(request_key)})
        message = BotMessage.objects.create(company_id=user.company_id, conversation=conversation,
            question=question, page_path=payload['path'], job=job)
        conversation.pending_job = job
        conversation.save(update_fields=['pending_job', 'updated_at'])
    return message


def company_profile(user):
    company = user.company
    profile = BusinessProfile.objects.filter(company_id=user.company_id).first()
    values = {key: getattr(profile, key) if profile else None for key in
        ['legal_name', 'entity_type', 'country', 'employee_count', 'business_description', 'vat_registered']}
    values.update(name=company.name, industry=company.industry, location=company.location,
                  interests=company.interests, years_of_operation=company.years_of_operation)
    return values


def record(source_id, title, data, module=None, **extra):
    return {'id': source_id, 'title': title, 'text': json.dumps(data, default=str, ensure_ascii=False),
            'kind': 'company_record', 'module': module, 'locator': 'Live company database', **extra}


def evidence(user, bot, page, query):
    capabilities = set(bot.capabilities)
    records, modules = [], {'bot'}
    if page not in ('general', 'funding'):
        modules.add(page)
    profile = company_profile(user) if 'profile' in capabilities else {}
    if profile:
        records.append(record('B:profile', 'Saved company profile (declared facts)', profile))
    if 'financial' in capabilities:
        financial = financial_snapshot(user, user.company_id)
        modules.update(module for module in FINANCIAL_MODULES if can_access_app(user, module))
        for row in financial.pop('periods', []):
            records.append(record('B:ledger:' + row['period'], 'Accounting: ' + row['period'],
                {**row, 'currency': financial['ledger_currency'], 'basis': financial['basis']}, 'accounting'))
        records.append(record('B:finance', 'Financial records and their limitations', financial))
    if 'operations' in capabilities and can_access_app(user, 'tasks'):
        from functionalities.tasks.queries import accessible_tasks
        tasks = accessible_tasks(user).filter(company_id=user.company_id)
        modules.add('tasks')
        records.append(record('B:tasks', 'Accessible project tasks', {'total': tasks.count(),
            'completed': tasks.filter(completed_at__isnull=False).count()}, 'tasks'))
        candidates = tasks.annotate(text=Concat('title', Value(' '), 'description', output_field=TextField()))
        for score, task in rank_all_chunks(query, candidates, limit=bot.retrieval_limit):
            row = {key: getattr(task, key) for key in ['title', 'description', 'priority', 'due_date', 'completed_at']}
            records.append(record('B:task:' + str(task.pk), 'Project task', row, 'tasks'))
    # Curated adapters: no arbitrary model/field names from users or the language model.
    if 'operations' in capabilities:
        for module, model_name in [('sales', 'SalesOrder'), ('purchasing', 'PurchaseOrder'),
                                   ('expenses', 'Expense'), ('inventory', 'StockMovement')]:
            if not can_access_app(user, module):
                continue
            model = apps.get_model(module, model_name)
            field = 'status' if module != 'inventory' else 'movement_type'
            # Inventory versions use different movement classification names.
            if field not in {item.name for item in model._meta.fields}:
                data = {'record_count': model.objects.filter(company_id=user.company_id).count()}
            else:
                data = list(model.objects.filter(company_id=user.company_id).values(field).annotate(count=Count('pk')))
            modules.add(module)
            records.append(record('B:' + module, module.title() + ' recorded activity', data, module))
        if page in PAGE_RECORDS and can_access_app(user, page):
            rows, fields = workspace_records(user, page)
            expressions = []
            for field in fields:
                expressions.extend([field, Value(' ')])
            candidates = rows.annotate(text=Concat(*expressions, output_field=TextField()))
            records.append(record('B:workspace', page.title() + ' accessible records', {'workspace': page, 'record_count': rows.count()}, page))
            for score, item in rank_all_chunks(query, candidates, limit=bot.retrieval_limit):
                data = {field: getattr(item, field) for field in fields}
                records.append(record('P:' + page + ':' + str(item.pk), page.title() + ' business record', data, page))
    if 'products' in capabilities and can_access_app(user, 'products'):
        model = apps.get_model('products', 'Product')
        modules.add('products')
        candidates = model.objects.filter(company_id=user.company_id, is_active=True).annotate(
            text=Concat('name', Value(' '), 'description', output_field=TextField()))
        for score, product in rank_all_chunks(query, candidates, limit=bot.retrieval_limit):
            row = {key: getattr(product, key) for key in ['name', 'description', 'product_type']}
            records.append(record('B:product:' + str(product.pk), 'Company product or service', row, 'products'))
    # Rank all stored public opportunities, with bounded memory. Never claim eligibility.
    if 'funding' in capabilities and page == 'funding':
        from apps.academy.funding_directory import funding_queryset
        discovery = query + ' ' + ' '.join(str(profile.get(key) or '') for key in
            ['industry', 'business_description', 'interests', 'location'])
        candidates = funding_queryset({'status': 'available'}).annotate(text=Concat(
            'title', Value(' '), 'provider', Value(' '), 'description', Value(' '), 'eligibility',
            Value(' '), 'country', Value(' '), 'funding_type', output_field=TextField()))
        for score, opportunity in rank_all_chunks(discovery, candidates, limit=bot.retrieval_limit):
            data = {key: getattr(opportunity, key) for key in ['title', 'provider', 'country', 'funding_type',
                'closes_on', 'source_status', 'eligibility', 'description', 'audiences', 'opens_on', 'last_seen_at']}
            item = record('F:' + str(opportunity.pk), opportunity.title, data,
                url=opportunity.application_url or opportunity.source_url, kind='funding_directory', locator='Stored public funding directory')
            item['score'] = round(score, 4)
            records.append(item)
    if page == 'academy' and 'profile' in capabilities:
        from apps.academy.models import DiagnosticSubmission
        submission = DiagnosticSubmission.objects.filter(company_id=user.company_id, user=user).order_by('-created_at').first()
        if submission:
            records.append(record('B:diagnostic', 'Your saved business diagnostic answers', {
                'answers': submission.answers, 'category_scores': submission.category_scores,
                'total_score': submission.total_score, 'recommendations': submission.recommendations,
                'saved_at': submission.created_at}, 'academy'))
    ranked = sorted(zip(bm25(query + ' ' + page, [r['text'] for r in records]), records),
                    key=lambda item: item[0], reverse=True)
    selected = [dict(item, score=round(score, 4)) for score, item in ranked if score > 0][:bot.retrieval_limit]
    # Always give the funding assistant both the profile and its ranked opportunities.
    if page == 'funding':
        selected = [r for r in records if r['id'] == 'B:profile'] + [r for r in records if r['kind'] == 'funding_directory'] + selected[:2]
    if page == 'academy':
        selected = [r for r in records if r['id'] == 'B:diagnostic'] + selected
    if 'knowledge' in capabilities:
        chunks = KnowledgeChunk.objects.filter(company_id=user.company_id, source__company_id=user.company_id,
            source__status='verified', source__rights_confirmed=True).exclude(source__kind='website')
        from .data_access import source_queryset
        chunks = chunks.filter(source_id__in=source_queryset(user, for_bot=True).values('pk'))
        if bot.agent_id:
            chunks = chunks.filter(source_id__in=AgentSource.objects.filter(company_id=user.company_id,
                agent_id=bot.agent_id).values_list('source_id', flat=True))
        chunks = chunks.select_related('source').defer('embedding', 'source__cleaned_text').order_by('pk')
        for score, chunk in rank_all_chunks(query, chunks, limit=bot.retrieval_limit):
            selected.append({'id': 'C' + str(chunk.pk), 'title': chunk.source.title, 'text': chunk.text,
                'kind': 'verified_knowledge', 'source_id': chunk.source_id, 'locator': chunk.locator, 'score': round(score, 4)})
    unique = {item['id']: item for item in selected}
    from .data_access import safe_sources
    return safe_sources(list(unique.values())), sorted(modules), profile


def execute(user, payload):
    """The queue calls this after claiming a lease; all facts are retrieved afresh."""
    bot = require_bot(user, payload['page'], payload['path'])
    from .bot_policy import POLICY, refusal, output_refusal
    from .data_access import permission_refusal
    blocked = permission_refusal(user, payload['question']) or refusal(payload['question'])
    if blocked:
        category, answer = blocked
        return {'page': payload['page'], 'answer': answer, 'provider': 'scope_guard', 'guard': category,
            'sources': [], 'access_modules': ['bot'], 'follow_ups': ['What can you help with in this workspace?'],
            'policy_digest': policy_digest(bot), 'retrieved_at': timezone.now().isoformat()}
    message = BotMessage.objects.select_related('conversation').get(company_id=user.company_id,
        conversation_id=payload['conversation_id'], job__requested_by=user, job__request_key=payload['request_key'])
    earlier = BotMessage.objects.filter(company_id=user.company_id, conversation=message.conversation,
        pk__lt=message.pk, job__status='completed').exclude(job__result__provider='scope_guard').select_related('job').order_by('-id')[:6]
    history = [{'question': item.question[:600], 'answer': accessible_result(user, item.job.result).get('answer', '')[:600]}
               for item in reversed(list(earlier))]
    # Past answers identify the topic; only freshly retrieved records supply facts.
    query = payload['question'] + '\n' + '\n'.join(item['question'] for item in history[-3:])
    sources, modules, profile = evidence(user, bot, payload['page'], query)
    base = {'page': payload['page'], 'access_modules': modules, 'policy_digest': policy_digest(bot),
            'knowledge_source_ids': sorted({s['source_id'] for s in sources if s.get('source_id')}),
            'sources': sources, 'provider': 'retrieved_records', 'answer': '', 'follow_ups': [],
            'retrieved_at': timezone.now().isoformat()}
    meaningful = [s for s in sources if s['kind'] == 'funding_directory'] if payload['page'] == 'funding' else sources
    conversational = conversational_reply(payload['question'])
    if conversational:
        base.update(answer=conversational, provider='conversation', sources=[], follow_ups=['What business challenge are you working on?'])
        return base
    if not meaningful:
        base['answer'] = ('I could not find supporting records for that question. Add relevant business records or ask your administrator to upload and verify knowledge sources.')
        if payload['page'] == 'funding':
            base['answer'] = 'I could not find a matching opportunity in the stored funding directory. Update your business description, industry and funding interests, or ask an administrator to refresh the directory.'
        return base  # No model call without retrieved, question-relevant material.
    if bot.generate_explanation:
        from .small_rag import complete as small_complete
        from .ollama import complete as ollama_complete
        context = {'question': payload['question'], 'company': {'id': user.company_id, 'name': user.company.name},
            'tools': {}, 'sources': [{**source, 'text': source['text'][:2200]} for source in sources],
            'allowed_ids': [source['id'] for source in sources], 'conversation': history,
            'earlier_agents': [], 'agent_objective': bot.instructions or 'Help with this business workspace.',
            'page_bot_model': bot.model}
        system = (POLICY + ' Answer only from the supplied retrieved records. '
            'Say when information is missing. Use source identifiers for factual claims. Never invent numbers, deadlines, funding or eligibility. '
            'Funding matches are suggestions requiring the applicant to verify eligibility and current availability. '
            'Use prior conversation only to understand follow-ups. Administrator guidance: ' + bot.instructions[:600])
        context['question'] = payload['question']
        context['page_bot_instructions'] = system
        try:
            config = SimpleNamespace(model=bot.model)
            completion = small_complete(context) if bot.model.lower().startswith('tinyllama') else ollama_complete(config, context,
                system_prompt=system + ' Return JSON with answer (string), recommendations (array) and citations (array of supplied source IDs).')
            base.update(answer=completion['answer'], provider=completion.get('provider'),
                limitation=completion.get('limitation', ''), evidence_check=completion.get('evidence_check', {}))
            output_block = output_refusal(base['answer'])
            if output_block:
                base.update(answer=output_block, provider='scope_guard', guard='generated_code', sources=[], knowledge_source_ids=[])
        except (ValueError, RuntimeError, MemoryError):
            base.update(answer='The local model could not finish. You can review the retrieved records below or retry.', provider='evidence_only')
    else:
        base['answer'] = 'Here are the company records and knowledge passages retrieved for your question.'
    if payload['page'] == 'funding':
        missing = [label for key, label in [('business_description', 'business activities'), ('industry', 'industry'),
            ('location', 'location'), ('interests', 'funding purpose and amount needed')] if not profile.get(key)]
        base['missing_profile_fields'] = missing
        base['follow_ups'] = ['Why are these opportunities relevant to our business?', 'What eligibility details still need checking?']
        base['answer'] += '\n\nThese are relevance matches from the stored directory. Confirm eligibility and availability with each provider.'
        if missing:
            base['answer'] += '\nTo improve matching, add: ' + ', '.join(missing) + ' in your company profile.'
    else:
        base['follow_ups'] = ['Explain the supporting records.', 'What information is missing?', 'What should we do next?']
    return base


def conversational_reply(question):
    import re
    text = re.sub(r'[^a-z ]', '', question.casefold()).strip()
    if text in ('hi', 'hello', 'hey', 'good morning', 'good afternoon'):
        return 'Hello! I can help you work through a business challenge, explain your diagnostic, or discuss records you can access. What would you like to work on?'
    if text in ('thanks', 'thank you', 'thank you very much'):
        return "You are welcome. What would you like to work on next?"
    if text in ('how are you', 'how are you doing'):
        return 'I am ready to help. How is your business doing today?'
    return None
