from datetime import timedelta

from django.test import Client, TestCase
from django.urls import reverse
from django.utils import timezone

from apps.accounts.models import User
from apps.accounts.test_helpers import verified_user
from apps.academy.funding_directory import unseen_opportunities
from apps.academy.funding_sources import SOURCES, record, save_records
from apps.academy.models import FundingOpportunity, FundingOpportunityView
from apps.companies.models import Company


class FundingNotificationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        company = Company.objects.create(name='Notifications SME', slug='notifications-sme')
        other = Company.objects.create(name='Other business', slug='notifications-other')
        cls.owner = verified_user(User.objects, company=company, username='notification-owner', role='admin')
        cls.colleague = verified_user(User.objects, company=company, username='notification-colleague')
        cls.other = verified_user(User.objects, company=other, username='notification-other')
        cls.tender = FundingOpportunity.objects.create(slug='new-tender', title='New tender', provider='Municipality', funding_type='tender', is_published=True)
        cls.grant = FundingOpportunity.objects.create(slug='new-grant', title='New grant', provider='Agency', funding_type='grant', is_published=True)

    def setUp(self):
        self.client.force_login(self.owner)

    def test_list_and_header_show_unseen_without_marking_read(self):
        response = self.client.get(reverse('academy:funding_directory'))
        self.assertEqual(response.context['view_mode'], 'auto')
        self.assertEqual(response.context['funding_notification_count'], 2)
        self.assertContains(response, 'data-funding-new')
        self.assertContains(response, 'Funding and tender notifications: 2 unread')
        self.assertFalse(FundingOpportunityView.objects.exists())
        self.assertTrue(all(item.is_unseen for item in response.context['page']))

    def test_detail_clears_only_viewers_receipt_and_persists_across_sessions(self):
        url = reverse('academy:funding_detail', args=[self.tender.pk])
        response = self.client.get(url)
        self.assertContains(response, 'New tender')
        self.assertEqual(response.context['funding_notification_count'], 1)
        self.client.get(url)
        self.assertEqual(FundingOpportunityView.objects.count(), 1)
        self.client.logout()
        self.client.force_login(self.owner)
        response = self.client.get(reverse('academy:funding_directory'))
        self.assertFalse(next(item for item in response.context['page'] if item.pk == self.tender.pk).is_unseen)
        for user in (self.colleague, self.other):
            self.assertEqual(unseen_opportunities(user).count(), 2)

    def test_async_receipt_is_idempotent_and_ignores_supplied_user(self):
        url = reverse('academy:funding_viewed', args=[self.grant.pk])
        self.assertEqual(self.client.get(url).status_code, 405)
        for _ in range(2):
            response = self.client.post(url, {'user': self.other.pk})
            self.assertEqual(response.json()['unread_count'], 1)
        receipt = FundingOpportunityView.objects.get()
        self.assertEqual(receipt.user, self.owner)
        self.assertEqual(receipt.opportunity, self.grant)

    def test_hidden_expired_and_withdrawn_are_not_notifications(self):
        hidden = FundingOpportunity.objects.create(slug='hidden', title='Private draft', provider='Agency')
        FundingOpportunity.objects.create(slug='old', title='Old tender', provider='Agency', is_published=True, closes_on=timezone.localdate()-timedelta(days=1))
        FundingOpportunity.objects.create(slug='withdrawn', title='Withdrawn', provider='Agency', is_published=True, source_status='withdrawn')
        self.assertEqual(unseen_opportunities(self.owner).count(), 2)
        self.assertEqual(self.client.get(reverse('academy:funding_detail', args=[hidden.pk])).status_code, 404)
        self.assertEqual(self.client.post(reverse('academy:funding_viewed', args=[hidden.pk])).status_code, 404)
        self.assertFalse(FundingOpportunityView.objects.exists())

    def test_unseen_filter_and_new_arrival_after_viewing(self):
        self.client.get(reverse('academy:funding_detail', args=[self.tender.pk]))
        response = self.client.get(reverse('academy:funding_directory'), {'unseen': '1', 'view': 'table'})
        self.assertEqual([item.pk for item in response.context['page']], [self.grant.pk])
        FundingOpportunity.objects.create(slug='arrival', title='Another grant', provider='Agency', is_published=True)
        self.assertEqual(unseen_opportunities(self.owner).count(), 2)

    def test_repeat_import_does_not_make_viewed_record_new_again(self):
        row = record(SOURCES['etenders'], 'import-1', 'Imported tender', funding_type='tender')
        save_records('etenders', [row])
        opportunity = FundingOpportunity.objects.get(external_id='import-1')
        self.client.get(reverse('academy:funding_detail', args=[opportunity.pk]))
        row['title'] = 'Updated imported tender'
        save_records('etenders', [row])
        self.assertFalse(unseen_opportunities(self.owner).filter(pk=opportunity.pk).exists())

    def test_anonymous_and_csrf_protection(self):
        url = reverse('academy:funding_viewed', args=[self.tender.pk])
        self.client.logout()
        self.assertEqual(self.client.post(url).status_code, 302)
        protected = Client(enforce_csrf_checks=True)
        protected.force_login(self.owner)
        self.assertEqual(protected.post(url).status_code, 403)
        self.assertFalse(FundingOpportunityView.objects.exists())
