"""Bounded-memory full-corpus search and conservative business-scope routing."""
import heapq
import math
import re
from collections import Counter
from .intelligence.ranking import tokens

STOP = set('a an the and or to for in of on is are it this that can could would please help me my our how what why when do does i we you tell about explain review'.split())
BUSINESS = set('business finance financial ledger revenue profit margin cash cost costs expense expenses invoice invoices collection collections payment payments sales customer customers marketing pricing price operations delivery inventory stock supplier purchasing purchase procurement payroll employee employees hiring staff leadership management strategy strategic planning compliance tax vat uif cipc company companies accounting maturity forecast growth turnover entrepreneurship working capital budget budgeting debt equity receivables payables hr production process procedures workflow risk risks assets liabilities'.split())
ALIASES = {'finances': 'finance financial', 'money': 'cash finance', 'bills': 'invoices payments', 'owed': 'receivables outstanding', 'workers': 'employees human resources', 'selling': 'sales marketing', 'spending': 'expenses costs', 'advertising': 'marketing campaigns'}


def query_plan(question, agent, optimise=False):
    words = tokens(question)
    greeting = bool(re.fullmatch(r'\s*(hi|hello|hey|good morning|good afternoon|good evening|thanks|thank you)[!.,\s]*', question, re.I))
    meaningful = [word for word in words if word not in STOP]
    expanded = list(meaningful)
    if optimise:
        for word in meaningful:
            expanded.extend(ALIASES.get(word, '').split())
    query = ' '.join(dict.fromkeys(expanded)) if optimise else question
    scope_words = set(tokens(agent.function)) | BUSINESS | set(ALIASES)
    in_scope = bool(set(expanded) & scope_words)
    unrelated = bool(re.search(r'\b(world cup|football score|capital of (france|germany|italy)|horoscope|celebrity gossip|write (a )?(poem|love letter)|tell (me )?a joke)\b', question, re.I))
    if unrelated:
        in_scope = False
    if not in_scope and not greeting and not unrelated:
        # Explicitly selected domain titles may extend a company's business vocabulary.
        domain_words = set(tokens(' '.join(agent.sources.filter(company_id=agent.company_id, status='verified').exclude(domain__isnull=True).values_list('domain__name', flat=True))))
        in_scope = bool((set(expanded) - STOP) & domain_words)
    suggestions = [f'What should we improve in our {agent.function} processes?', 'How can we improve invoice collections?', 'What does our verified business guidance recommend?']
    return {'original': question, 'search_query': query[:6000], 'optimised': optimise, 'greeting': greeting, 'in_scope': in_scope, 'suggestions': suggestions}


def rank_all_chunks(query, queryset, limit=80):
    terms = set(tokens(query)) - STOP
    if not terms:
        return []
    count, total, df = 0, 0, Counter()
    for text in queryset.values_list('text', flat=True).iterator(chunk_size=256):
        words = tokens(text)
        count += 1
        total += len(words)
        df.update(terms.intersection(words))
    average = total / max(count, 1) or 1
    best = []
    for chunk in queryset.iterator(chunk_size=256):
        words = tokens(chunk.text)
        frequencies = Counter(words)
        score = 0
        for term in terms:
            tf = frequencies[term]
            if tf:
                idf = math.log(1+(count-df[term]+.5)/(df[term]+.5))
                score += idf*tf*2.2/(tf+1.2*(.25+.75*len(words)/average))
        if score > 0:
            item = (score, chunk.pk, chunk)
            if len(best) < limit:
                heapq.heappush(best, item)
            elif item[:2] > best[0][:2]:
                heapq.heapreplace(best, item)
    return [(score, chunk) for score, _, chunk in sorted(best, reverse=True)]
