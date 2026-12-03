"""Bounded, read-only agent and ordered workflow execution with persisted audit."""
import uuid
from django.db import transaction
from django.utils import timezone
from apps.ai.models import AIConfiguration, AgentRun, Agent
from apps.accounts.access_policy import can_access_app
from apps.companies.tenancy import company_context
from .company_data import require_company, financial_snapshot, operational_snapshot
from .intelligence.financial import calculate, serial, forecast
from .knowledge import retrieve_sources, ranking_score
from .intelligence.ranking import bm25
from .web_sources import fetch_page, validate_url
from .providers import local_complete, gemini_complete
from .data_access import run_data_allowed

TOOLS = ['financial', 'operations', 'knowledge', 'web_browser', 'maturity', 'forecast', 'compliance']


def progress(run, value, message):
    run.progress = value
    run.events = [*run.events, {'at': timezone.now().isoformat(), 'progress': value, 'message': message}]
    run.save(update_fields=['progress', 'events'])


def step_result(run, agent, user, config, previous):
    def checking_evidence():
        progress(run, 85, 'Checking the draft against the supplied evidence and supported wording checks.')
    if agent.company_id != user.company_id or not agent.enabled:
        raise ValueError('Agent is disabled or does not belong to this company.')
    from .bot_policy import refusal
    from .data_access import permission_refusal
    blocked = permission_refusal(user, run.question) or refusal(run.question)
    if blocked:
        category, answer = blocked
        return {'agent_id': agent.pk, 'agent_name': agent.name, 'objective': agent.objective,
            'tools_enabled': agent.tools, 'tools': {}, 'sources': [], 'warnings': [],
            'query_plan': {'in_scope': False, 'guard': category},
            'completion': {'answer': answer, 'recommendations': [], 'citations': [],
                'provider': 'scope_router' if category == 'scope' else 'scope_guard',
                'suggested_queries': ['What should we improve in our business?']}}
    from .search_policy import query_plan
    plan = query_plan(run.question, agent, run.request_options.get('optimise_query', False))
    conversation = []
    parent_id = run.request_options.get('parent_run_id')
    if parent_id:
        parent = AgentRun.objects.filter(pk=parent_id,company_id=user.company_id,requested_by=user,status='completed').first()
        if not parent or (parent.agent_id,parent.workflow_id) != (run.agent_id,run.workflow_id) or not run_data_allowed(user, parent.result):
            raise ValueError('This conversation is unavailable for the selected agent and user.')
        conversation = [{'question':parent.question[:1000], 'answer':' '.join(step.get('completion',{}).get('answer','') for step in parent.result.get('steps',[]))[:1000]}]
        if not plan['greeting']:
            topic = parent.request_options.get('conversation_topic',parent.question)
            plan = query_plan(run.question + '\nConversation topic: ' + topic[:1000] + '\nPrevious business question: ' + parent.question[:1000],agent,run.request_options.get('optimise_query',False))
            plan['original'] = run.question
            plan['uses_follow_up_context'] = True
    if plan['greeting'] or not plan['in_scope']:
        answer = f"Hello! I can help with {agent.function} and your company's business questions." if plan['greeting'] else f"Please ask a question pertaining to {agent.function} or your company's business operations. I cannot answer that unrelated question."
        return {'agent_id': agent.pk, 'agent_name': agent.name, 'objective': agent.objective, 'tools_enabled': agent.tools,
            'tools': {}, 'sources': [], 'warnings': [], 'query_plan': plan,
            'completion': {'answer': answer, 'recommendations': [], 'citations': [], 'provider': 'scope_router',
                'suggested_queries': plan['suggestions'], 'limitation': 'Conservative scope routing uses business terms and selected source domains; ambiguous wording may require rephrasing.'}}
    tools, sources, warnings = {}, [], []
    selected = set(agent.tools)
    if 'compliance' in selected and not any(can_access_app(user, tool) for tool in ('accounting', 'finance')):
        return {'agent_id': agent.pk, 'agent_name': agent.name, 'objective': agent.objective,
            'tools_enabled': agent.tools, 'tools': {}, 'sources': [], 'warnings': [], 'query_plan': plan,
            'completion': {'answer': 'Your current permissions do not allow access to financial compliance records. Ask your company administrator for Accounting or Finance access.',
                'recommendations': [], 'citations': [], 'provider': 'scope_guard'}}
    import re
    if re.search(r'\b(finances|financial performance|ledger revenue|invoice collections)\b',run.question,re.I) and 'financial' not in selected and not re.search(r'\b(compliance|tax|vat|uif|cipc)\b',run.question,re.I):
        financial_agent = next((item for item in Agent.objects.filter(company_id=user.company_id,enabled=True,function='finance') if 'financial' in item.tools),None)
        return {'agent_id':agent.pk,'agent_name':agent.name,'objective':agent.objective,'tools_enabled':agent.tools,'tools':{},'sources':[],'warnings':[],'query_plan':plan,
            'completion':{'answer':'This agent does not have financial-record access configured. Choose Finance Advisor to review ledger figures and invoice balances. Compliance Advisor handles compliance screening.',
                'provider':'scope_router','recommendations':[],'citations':[],'suggested_agent_id':financial_agent.pk if financial_agent else None,
                'limitation':'Agent tool boundaries are preserved; no financial records were read for this request.'}}
    if 'compliance' in selected:
        progress(run, 25, 'Checking built-in compliance rules against declared company details. No website required.')
        from .compliance import compliance_snapshot
        tools['compliance'] = compliance_snapshot(user, user.company_id)
    data = None
    if selected.intersection({'financial', 'forecast', 'maturity'}):
        data = financial_snapshot(user, user.company_id)
    if 'financial' in selected:
        tools['financial'] = data
        periods = data['periods']
        tools['metrics'] = {key: serial(value) for key, value in calculate(periods[-1] if periods else {}, periods[-2] if len(periods) > 1 else {}).items()}
    closed_periods = [row for row in (data or {}).get('periods', []) if row['complete_month']]
    observed_tail = []
    for row in reversed(closed_periods):
        if row['revenue'] is None:
            break
        observed_tail.insert(0, row)
    if 'forecast' in selected:
        tools['forecast'] = forecast(observed_tail)
        if tools['forecast'] is None:
            warnings.append('Forecast unavailable: at least three consecutive complete months with observed revenue are required.')
    if 'operations' in selected:
        tools['operations'] = operational_snapshot(user, user.company_id)
    if 'maturity' in selected:
        from .maturity_advisor import maturity_snapshot
        tools['maturity'] = maturity_snapshot(user,user.company_id,data,use_evidence='knowledge' in selected)
    if 'knowledge' in selected:
        progress(run, 40, 'Checking selected verified uploads. If none are available, company tools and built-in rules can still run.')
        sources = retrieve_sources(agent, plan['search_query'], user=user)
        # Website whitelist revocation also excludes previously approved website text.
        filtered = []
        for source in sources:
            if source['kind'] == 'website':
                try:
                    if not config.web_enabled or 'web_browser' not in selected:
                        continue
                    validate_url(source['url'], user.company_id)
                except ValueError:
                    continue
            filtered.append(source)
        sources = filtered
    if run.request_options.get('web_urls') and 'web_browser' in selected:
        for index, url in enumerate(run.request_options['web_urls'], 1):
            final_url, text = fetch_page(url, user.company_id)
            words = text.split()
            chunks = [' '.join(words[start:start + 250]) for start in range(0, min(len(words), 20000), 220)]
            ranked = sorted(zip(bm25(run.question, chunks), range(len(chunks))), key=ranking_score, reverse=True)[:2]
            for score, position in ranked:
                if score <= 0:
                    continue
                sources.append({'id': f'W{index}-{position}', 'title': final_url, 'url': final_url, 'kind': 'unverified_live_website',
                    'locator': f'web words {position * 220 + 1}', 'text': chunks[position], 'license': 'Website terms apply; not ingested into the verified knowledge base',
                    'retrieved_at': timezone.now().isoformat(), 'score': round(score, 5)})
    if run.request_options.get('web_urls') and 'web_browser' not in selected:
        warnings.append('This agent has no web browser tool; supplied website URLs were not fetched.')
    from .data_access import safe_sources
    sources = safe_sources(sources)
    allowed = [f'T:{name}' for name, value in tools.items() if value is not None] + [source['id'] for source in sources]
    allowed += [check['id'] for check in tools.get('compliance', {}).get('checks', [])]
    from apps.ai.models import BusinessProfile
    declared_activities = BusinessProfile.objects.filter(company_id=user.company_id).values_list('business_description', flat=True).first() or ''
    context = {'company': {'id': user.company_id, 'name': user.company.name, 'declared_business_activities': declared_activities,
        'context_basis': 'Owner-declared description; not independently verified processes or proof of compliance.'}, 'agent_objective': agent.objective,
        'question': run.question, 'tools': tools, 'sources': sources, 'earlier_agents': previous, 'allowed_ids': allowed,
        'conversation': conversation, 'conversation_basis':'Prior conversation identifies the topic only; current evidence and company tools determine facts.'}
    if not sources and not tools:
        completion = {'answer': f'I could not find verified evidence for that question. Please ask a question pertaining to the selected {agent.function} sources, or upload and verify relevant material.',
            'recommendations': [], 'citations': [], 'provider': 'scope_router', 'suggested_queries': plan['suggestions'],
            'limitation': 'No supporting source was retrieved; no language model was called.'}
        return {'agent_id': agent.pk, 'agent_name': agent.name, 'objective': agent.objective, 'tools_enabled': agent.tools,
            'tools': tools, 'sources': sources, 'warnings': warnings, 'query_plan': plan, 'completion': completion}
    if 'compliance' in selected and selected <= {'compliance', 'knowledge'} and (not run.request_options.get('ai_explanation') or tools['compliance'].get('missing_details')):
        completion = local_complete(context)
        completion['answer'] = completion['answer'].replace('Local evidence report. No language model was called.', 'Company compliance screening using built-in official-source rules. No website or textbook upload is required.')
        completion['provider'] = 'compliance_rules'
        completion['limitation'] = 'Rule-based screening of declared facts, not a legal compliance certificate. AI explanation is optional.'
    elif config.provider == 'ollama':
        progress(run, 75, 'Waiting for the local Ollama model to write an AI explanation. Company checks are complete.')
        from .ollama import complete
        try:
            if (config.model or 'tinyllama:latest').lower().startswith('tinyllama'):
                from .small_rag import complete as small_complete
                completion = small_complete(context, on_check=checking_evidence)
            else:
                completion = complete(config, context)
        except (ValueError, MemoryError, RuntimeError) as exc:
            if not config.allow_local_fallback:
                raise
            from .small_rag import complete as small_complete
            warnings.append('Primary local model unavailable. Using the configured local RAG fallback.')
            completion = small_complete(context, str(exc)[:300], on_check=checking_evidence)
    else:
        progress(run, 75, 'Writing the evidence report with the configured provider.')
        try:
            completion = gemini_complete(config, context) if config.provider == 'gemini' else local_complete(context)
        except (ValueError, MemoryError, RuntimeError) as exc:
            if not config.allow_local_fallback:
                raise
            from .small_rag import complete as small_complete
            warnings.append('Primary provider unavailable. Using the configured local RAG fallback.')
            completion = small_complete(context, str(exc)[:300], on_check=checking_evidence)
    from .bot_policy import output_refusal
    prohibited_output = output_refusal(completion.get('answer', ''))
    if prohibited_output:
        completion = {'answer': prohibited_output, 'recommendations': [], 'citations': [], 'provider': 'scope_guard'}
    if 'compliance' in tools:
        completion['missing_details'] = tools['compliance'].get('missing_details', [])
        completion['details_url'] = '/ai/studio/business/'
        if completion['missing_details']:
            completion['answer'] += '\n\nPlease go to Company & Compliance and fill in: ' + ', '.join(completion['missing_details']) + '. Missing values remain unknown.'
    return {'agent_id': agent.pk, 'agent_name': agent.name, 'objective': agent.objective, 'tools_enabled': agent.tools,
        'tools': tools, 'sources': sources, 'warnings': warnings, 'query_plan': plan, 'completion': completion}


def execute(user, *, question, request_key, agent=None, workflow=None, web_urls=None, optimise_query=False, ai_explanation=False, parent_run_id=None, _retry=False):
    require_company(user, user.company_id)
    if not can_access_app(user, 'ai', 'POST'):
        from django.core.exceptions import PermissionDenied
        raise PermissionDenied('Manage permission for the AI tool is required to run an agent.')
    options = {'web_urls': web_urls or []}
    if parent_run_id:
        parent = AgentRun.objects.filter(pk=parent_run_id,company_id=user.company_id,requested_by=user,status='completed').first()
        if not parent or (parent.agent_id,parent.workflow_id) != (getattr(agent,'pk',None),getattr(workflow,'pk',None)) or not run_data_allowed(user, parent.result):
            raise ValueError('This conversation is unavailable for the selected agent and user.')
        options['parent_run_id'] = parent_run_id
        options['conversation_topic'] = parent.request_options.get('conversation_topic',parent.question)[:1000]
    selected_config = AIConfiguration.objects.filter(company_id=user.company_id).first()
    if selected_config and selected_config.provider == 'ollama' and (selected_config.model or 'tinyllama:latest').lower().startswith('tinyllama'):
        ai_explanation = True
    if optimise_query:
        options['optimise_query'] = True
    if ai_explanation:
        options['ai_explanation'] = True
    with company_context(user.company_id):
        # A unique request key makes retries return the original run without another provider call.
        with transaction.atomic():
            run, created = AgentRun.objects.get_or_create(company_id=user.company_id, requested_by=user, request_key=request_key,
                defaults={'agent': agent, 'workflow': workflow, 'question': question, 'request_options': options})
        if not created:
            if (run.question, run.agent_id, run.workflow_id, run.request_options) != (question, getattr(agent, 'pk', None), getattr(workflow, 'pk', None), options):
                raise ValueError('This request key was already used with different input.')
            if not _retry or run.status == 'completed':
                return run
            run.status = 'running'
            run.error = ''
            run.save(update_fields=['status', 'error'])
        try:
            config = AIConfiguration.objects.filter(company_id=user.company_id).first() or AIConfiguration(company_id=user.company_id)
            progress(run, 10, 'Company identity, tool access and provider configuration checked.')
            if workflow:
                if workflow.company_id != user.company_id or not workflow.enabled:
                    raise ValueError('Workflow is disabled or unavailable.')
                agents = [step.agent for step in workflow.steps.filter(company_id=user.company_id).select_related('agent').order_by('position')]
            else:
                agents = [agent]
            if not agents or len(agents) > 3 or any(item is None for item in agents):
                raise ValueError('Choose one agent or a workflow of one to three agents.')
            results = []
            for index, configured_agent in enumerate(agents):
                progress(run, 15 + index * 70 // len(agents), f'Reading permitted tools and evidence for {configured_agent.name}.')
                earlier = [{'agent_name': item['agent_name'], 'completion': item['completion']} for item in results]
                results.append(step_result(run, configured_agent, user, config, earlier))
            used_providers = {item['completion']['provider'] for item in results}
            actual_models = {item['completion'].get('model', config.model if item['completion']['provider'] in ('ollama', 'gemini') else '') for item in results}
            run.result = {'company_id': user.company_id, 'provider': next(iter(used_providers)) if len(used_providers) == 1 else 'mixed', 'model': next(iter(actual_models)) if len(actual_models) == 1 else 'mixed', 'steps': results,
                'access_modules': [module for module in ['accounting', 'billing', 'expenses', 'finance', 'tasks', 'sales', 'purchasing'] if can_access_app(user, module)],
                'notice': 'Draft advice for human review. No company transactions or operational actions were executed.'}
            run.status = 'completed'
            progress(run, 100, 'Evidence report saved. Review recommendations before acting.')
        except Exception as exc:
            # Store no raw provider body, secrets, HTTP request or stack trace in user-visible history.
            run.status = 'failed'
            run.error = str(exc)[:300] if isinstance(exc, ValueError) else 'Execution failed. Check server logs and configuration; retry with a new request key.'
            progress(run, run.progress, run.error)
        run.finished_at = timezone.now()
        run.save(update_fields=['result', 'status', 'error', 'finished_at'])
        return run
