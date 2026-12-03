"""Create two isolated, synthetic companies for the SME bot acceptance workflow."""
import json
import secrets
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from apps.accounts.models import User
from apps.companies.models import Company
from apps.companies.tenancy import company_context
from apps.accounting.models import Account, JournalEntry
from apps.billing.models import Invoice, InvoiceLine, Payment
from apps.clients.models import Client
from apps.expenses.models import Expense, ExpenseCategory
from apps.tasks.models import Board, BoardColumn, Task, Project
from apps.ai.models import (AIConfiguration, AllowedWebsite, Agent, AgentSource, AgentWorkflow, WorkflowStep, KnowledgeSource, MaturityEvidence)
from functionalities.accounting.posting import post_source
from functionalities.billing.services import issue_invoice, record_payment
from functionalities.expenses.services import submit_expense, decide_expense, pay_expense
from functionalities.ai.company_data import month_start
from functionalities.ai.knowledge import ingest_source
from functionalities.ai.compliance import seed_rules, record_revision
from apps.ai.models import BusinessProfile, TurnoverDeclaration


class Command(BaseCommand):
    help = 'Seed two isolated SME Agent Studio demo companies, without modifying existing business records.'

    @transaction.atomic
    def handle(self, *args, **options):
        if not settings.DEBUG:
            raise CommandError('This synthetic seed command is available only with DEBUG enabled.')
        seed_rules()
        credentials_path = Path(settings.BASE_DIR) / '.company-backups' / 'sme-bot-demo.json'
        credentials_path.parent.mkdir(parents=True, exist_ok=True)
        credentials = json.loads(credentials_path.read_text()) if credentials_path.exists() else {}
        for code, label, scale in [('sme-bot-alpha', 'SME Bot Demo Alpha', 1), ('sme-bot-beta', 'SME Bot Demo Beta', 7)]:
            company, created = Company.objects.get_or_create(slug=code, defaults={'name': label, 'industry': 'Fictional demo business'})
            if company.name != label or not company.is_active:
                raise CommandError(f'{code} already exists with a different name or inactive status. Seed stopped.')
            with company_context(company):
                accounts = {}
                for username, role in [('bot.admin', 'admin'), ('bot.manager', 'director'), ('bot.staff', 'staff')]:
                    email = f'{username}@{code}.example.test'
                    user, new = User.objects.get_or_create(company=company, username=username, defaults={'email': email, 'role': role,
                        'verified_email': email, 'email_verified_at': timezone.now(), 'first_name': 'Demo', 'last_name': username.split('.')[1].title()})
                    if new:
                        password = secrets.token_urlsafe(20)
                        user.set_password(password)
                        user.save(update_fields=['password'])
                        credentials[f'{code}/{username}'] = {'company': code, 'username': username, 'password': password}
                    accounts[username] = user
                admin = accounts['bot.admin']
                self.seed_company(company, admin, scale)
            self.stdout.write(f'{company.slug}: agents, verified demo procedures, workflow, seven months of ledger/invoice/expense activity and operational tasks ready.')
        # Credentials are deliberately excluded from reports and source control.
        credentials_path.write_text(json.dumps(credentials, indent=2), encoding='utf-8')
        self.stdout.write(self.style.SUCCESS(f'Demo credentials: {credentials_path}'))

    def seed_company(self, company, admin, scale):
        today = timezone.localdate()
        chart = {}
        for code, name, kind, role in [('1000', 'Bank', 'asset', 'bank'), ('1100', 'Receivables', 'asset', 'accounts_receivable'),
            ('2000', 'Payables', 'liability', 'accounts_payable'), ('2100', 'Output VAT', 'liability', 'output_vat'),
            ('1200', 'Input VAT', 'asset', 'input_vat'), ('3000', 'Capital', 'equity', None),
            ('4000', 'Sales', 'revenue', 'sales_revenue'), ('5000', 'Operating costs', 'expense', 'general_expense')]:
            chart[code], _ = Account.objects.get_or_create(company=company, code=code, defaults={'name': name, 'account_type': kind, 'system_role': role})
        post_source(source_type='ai_demo_capital', source_id=1, date=month_start(-6, today), reference='AI-DEMO-CAPITAL',
            description='Synthetic owner capital', user=admin, lines=[{'account': chart['1000'], 'debit': 100000 * scale}, {'account': chart['3000'], 'credit': 100000 * scale}])
        client, _ = Client.objects.get_or_create(company=company, name=f'{company.name} Synthetic Customer', defaults={'lead_owner': admin})
        category, _ = ExpenseCategory.objects.get_or_create(company=company, name='AI-DEMO Operating costs')
        for index, offset in enumerate(range(-6, 1)):
            start = month_start(offset, today)
            invoice, new = Invoice.objects.get_or_create(company=company, number=f'AI-DEMO-{start:%Y%m}', defaults={'client': client, 'created_by': admin,
                'issue_date': start, 'due_date': start + timedelta(days=14), 'currency': 'ZAR'})
            if new:
                InvoiceLine.objects.create(company=company, invoice=invoice, description='Synthetic monthly service', quantity=1, unit_price=(10000 + index * 1500) * scale, tax_rate=15)
                invoice = issue_invoice(invoice=invoice)
                record_payment(invoice=invoice, amount=(invoice.total * Decimal('.6')).quantize(Decimal('.01')), paid_on=start, user=admin, reference=f'AI-DEMO-PAY-{start:%Y%m}')
            expense, new = Expense.objects.get_or_create(company=company, description=f'AI-DEMO-COST-{start:%Y%m}', defaults={'category': category,
                'amount': (4000 + index * 400) * scale, 'incurred_on': start, 'submitted_by': admin})
            if new:
                expense = submit_expense(expense=expense)
                expense = decide_expense(expense=expense, decision='approved', user=admin, comment='Synthetic demo approval')
                pay_expense(expense=expense, paid_on=start, user=admin)
        AIConfiguration.objects.get_or_create(company=company, defaults={'provider': 'local', 'web_enabled': False})
        profile, new = BusinessProfile.objects.get_or_create(company=company, defaults={'legal_name': company.name,
            'registration_number': 'DEMO-NOT-A-REAL-REGISTRATION', 'entity_type': 'private_company', 'country': 'ZA',
            'incorporation_date': today.replace(year=today.year - 2, month=1, day=15), 'financial_year_end': today.replace(month=2, day=28),
            'employee_count': 5 * scale, 'employees_24h_month': True, 'processes_personal_data': True, 'vat_registered': False,
            'business_description': 'Fictional service company for SME integration acceptance testing.'})
        declaration, new = TurnoverDeclaration.objects.get_or_create(company=company, period_start=today - timedelta(days=365), period_end=today, currency='ZAR',
            defaults={'annual_turnover': 900000 * scale, 'taxable_supplies_12m': 850000 * scale, 'expected_taxable_supplies_12m': 1000000 * scale,
                'declared_by': admin, 'notes': 'Synthetic annual declaration. These are fictional owner-declared figures, separate from the seven seeded ledger months.'})
        if new:
            record_revision(admin, declaration, {}, {'annual_turnover': str(declaration.annual_turnover), 'currency': 'ZAR', 'synthetic': True})
        AllowedWebsite.objects.get_or_create(company=company, hostname='openstax.org')
        sources = []
        for title, kind, text in [('Demo operating procedure', 'procedure', f'{company.name} operating procedure. The operations manager reviews delivery tasks every morning. Customer orders require a recorded acceptance. The finance manager reviews overdue invoices every Friday, reconciles payments to bank entries, and approves expenses before payment. Monthly financial controls include ledger reconciliation. Team leaders document exceptions and handovers. This is synthetic test evidence, not a verified statement about a real company.'),
            ('Original demo finance teaching note', 'teaching_note', 'Original demo teaching note. Revenue is recognised separately from collections. Net margin is net profit divided by revenue, expressed as a percentage. Cash receipts and issued invoices must not be counted twice as revenue. Overdue invoice collection requires reviewing payment terms and contacting customers using an approved company procedure. This brief original note is not a textbook corpus or academic validation.')]:
            source = KnowledgeSource.objects.filter(company=company, title=title).first()
            if not source:
                source = ingest_source(admin, {'title': title, 'kind': kind, 'author': 'SME integration demo', 'license': 'Original synthetic demo material', 'rights_confirmed': True}, [('demo text', text)])
                source.status = 'verified'
                source.reviewed_by = admin
                source.reviewed_at = timezone.now()
                source.review_notes = 'Synthetic demo source reviewed for local acceptance testing; not a real textbook or independently audited operational evidence.'
                source.save()
            sources.append(source)
        for indicator in ['financial_controls', 'documented_processes', 'delivery_reliability']:
            MaturityEvidence.objects.get_or_create(company=company, indicator=indicator, defaults={'score': 2, 'source': sources[0], 'recorded_by': admin, 'rationale': 'Synthetic operating procedure demonstrates an established review process for testing.'})
        agents = []
        for name, function, tools in [('Financial & Growth Advisor', 'finance', ['financial', 'knowledge', 'forecast', 'maturity']),
            ('Operations Advisor', 'operations', ['operations', 'knowledge', 'web_browser'])]:
            agent, _ = Agent.objects.get_or_create(company=company, name=name, defaults={'function': function, 'objective': f'Review {function} evidence and propose practical actions with source citations. Explain missing information.', 'tools': tools})
            for source in sources:
                AgentSource.objects.get_or_create(company=company, agent=agent, source=source)
            agents.append(agent)
        workflow, _ = AgentWorkflow.objects.get_or_create(company=company, name='Finance then Operations Review')
        Agent.objects.get_or_create(company=company, name='Compliance Advisor', defaults={'function': 'compliance',
            'objective': 'Screen declared business facts against the official-source compliance catalogue. Explain missing information and track evidence without certifying compliance.',
            'tools': ['compliance', 'knowledge']})
        for index, agent in enumerate(agents):
            WorkflowStep.objects.get_or_create(company=company, workflow=workflow, position=index, defaults={'agent': agent})
        board, _ = Board.objects.get_or_create(company=company, name='AI-DEMO Operations', defaults={'owner': admin, 'description': 'Synthetic operational delivery board'})
        columns = []
        for index, name in enumerate(['To do', 'In progress', 'Done']):
            column, _ = BoardColumn.objects.get_or_create(company=company, board=board, name=name, defaults={'position': index})
            columns.append(column)
        for index, title in enumerate(['Review overdue invoices', 'Reconcile monthly ledger', 'Document delivery handovers']):
            Task.objects.get_or_create(company=company, board=board, title=title, defaults={'column': columns[index], 'creator': admin, 'assignee': admin, 'completed_at': timezone.now() if index == 2 else None})
        Project.objects.get_or_create(company=company, board=board, name='AI-DEMO Process Improvement', defaults={'created_by': admin, 'status': 'active', 'description': 'Synthetic operational improvement project'})
