from apps.accounts.test_helpers import verified_user
from io import StringIO
from unittest.mock import patch
from cryptography.fernet import Fernet
from django.conf import settings
from django.core import mail
from django.core.exceptions import ImproperlyConfigured
from django.core.management import call_command
from django.test import TestCase, Client, override_settings
from rest_framework.authtoken.models import Token
from apps.accounts.models import User
from apps.companies.models import Company, CompanyIntegration
from apps.companies.tenancy import company_context
from apps.companies.integrations import decrypt_values, encrypt_values, integration_value
from apps.companies.emailing import send_company_email

KEY = Fernet.generate_key().decode()


@override_settings(COMPANY_INTEGRATIONS_UI_ENABLED=True,COMPANY_INTEGRATION_ENCRYPTION_KEY=KEY,
                   EMAIL_BACKEND='django.core.mail.backends.locmem.EmailBackend',DEFAULT_FROM_EMAIL='System <system@example.test>')
class CompanyControlTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.a = Company.objects.create(slug='config-alpha',name='Config Alpha')
        cls.b = Company.objects.create(slug='config-bravo',name='Config Bravo')
        with company_context(cls.a):
            cls.owner = verified_user(User.objects,username='owner',password='Control-Password-912!',role='admin',email='owner@example.test')
            cls.staff = verified_user(User.objects,username='staff',password='Control-Password-912!')
        with company_context(cls.b):
            cls.other = verified_user(User.objects,username='owner',password='Control-Password-912!',role='admin',email='owner@example.test')
        with company_context(1):
            cls.platform = verified_user(User.objects,username='config-platform',password='Control-Password-912!',role='admin')

    def as_user(self,user):
        client = Client()
        client.force_login(user)
        return client

    def save_key(self,client,key='ALPHA-PRIVATE-KEY'):
        return client.post('/accounts/integrations/twilio_sms/',{'enabled':'on','TWILIO_API_KEY':key,'TWILIO_API_SECRET':'PRIVATE-SECRET','company':self.b.pk})

    def test_credentials_are_encrypted_scoped_and_never_echoed(self):
        client = self.as_user(self.owner)
        self.assertEqual(self.save_key(client).status_code,302)
        record = CompanyIntegration.all_companies.get()
        self.assertEqual(record.company_id,self.a.pk)
        self.assertNotIn('ALPHA-PRIVATE-KEY',record.encrypted_settings)
        self.assertEqual(decrypt_values(record)['TWILIO_API_KEY'],'ALPHA-PRIVATE-KEY')
        self.assertNotContains(client.get('/accounts/integrations/twilio_sms/'),'ALPHA-PRIVATE-KEY')
        self.assertNotContains(self.as_user(self.platform).get('/accounts/platform-companies/'),'ALPHA-PRIVATE-KEY')
        self.assertEqual(self.save_key(self.as_user(self.other),'BRAVO-PRIVATE-KEY').status_code,302)
        with company_context(self.a): self.assertEqual(integration_value('TWILIO_API_KEY','twilio_sms'),'ALPHA-PRIVATE-KEY')
        with company_context(self.b): self.assertEqual(integration_value('TWILIO_API_KEY','twilio_sms'),'BRAVO-PRIVATE-KEY')

    def test_blank_keeps_saved_values_clear_removes_and_disabled_never_falls_back(self):
        client = self.as_user(self.owner)
        self.save_key(client)
        client.post('/accounts/integrations/twilio_sms/',{'enabled':'on'})
        record = CompanyIntegration.all_companies.get()
        self.assertEqual(decrypt_values(record)['TWILIO_API_KEY'],'ALPHA-PRIVATE-KEY')
        client.post('/accounts/integrations/twilio_sms/',{})
        with override_settings(TWILIO_API_KEY='ENV-PRIVATE'),company_context(self.a):
            self.assertEqual(integration_value('TWILIO_API_KEY','twilio_sms'),'')
        client.post('/accounts/integrations/twilio_sms/',{'clear_credentials':'on'})
        record.refresh_from_db()
        self.assertEqual(record.encrypted_settings,'')

    def test_missing_key_fails_safely_and_ciphertext_is_bound_to_company(self):
        client = self.as_user(self.owner)
        with override_settings(COMPANY_INTEGRATION_ENCRYPTION_KEY=''):
            response = self.save_key(client)
            self.assertContains(response,'Configure COMPANY_INTEGRATION_ENCRYPTION_KEY')
            self.assertNotContains(response,'ALPHA-PRIVATE-KEY')
            self.assertFalse(CompanyIntegration.all_companies.exists())
        self.save_key(client)
        record = CompanyIntegration.all_companies.get()
        record.company_id = self.b.pk
        with self.assertRaises(ImproperlyConfigured): decrypt_values(record)

    def test_new_business_does_not_inherit_other_business_paid_provider_keys(self):
        with override_settings(TWILIO_API_KEY='PLATFORM-PRIVATE'),company_context(self.a):
            self.assertEqual(integration_value('TWILIO_API_KEY','twilio_sms'),'')
        with override_settings(TWILIO_API_KEY='PLATFORM-PRIVATE'),company_context(1):
            self.assertEqual(integration_value('TWILIO_API_KEY','twilio_sms'),'PLATFORM-PRIVATE')

    @override_settings(COMPANY_INTEGRATIONS_UI_ENABLED=False)
    def test_management_can_be_hidden_and_permissions_cannot_be_bypassed(self):
        self.assertEqual(self.as_user(self.owner).get('/accounts/integrations/').status_code,404)
        self.assertEqual(self.as_user(self.staff).get('/accounts/integrations/').status_code,403)
        self.assertEqual(self.as_user(self.owner).get('/accounts/platform-companies/').status_code,403)
        self.assertEqual(self.as_user(self.owner).post(f'/accounts/platform-companies/{self.b.pk}/status/',{'action':'deactivate'}).status_code,403)

    def test_platform_toggle_revokes_access_and_shows_deactivation_page(self):
        owner_client = self.as_user(self.owner)
        other_client = self.as_user(self.other)
        token = Token.objects.create(user=self.owner)
        platform = self.as_user(self.platform)
        url = f'/accounts/platform-companies/{self.a.pk}/status/'
        self.assertEqual(platform.get(url).status_code,405)
        self.assertEqual(platform.post(url,{'action':'deactivate'}).status_code,302)
        self.a.refresh_from_db()
        self.assertFalse(self.a.is_active)
        self.assertFalse(Token.objects.filter(key=token.key).exists())
        response = owner_client.get('/academy/',follow=True)
        self.assertContains(response,'Your company has been deactivated')
        self.assertContains(response,'Config Alpha')
        self.assertEqual(other_client.get('/academy/').status_code,200)
        self.owner.refresh_from_db()
        self.assertTrue(self.owner.is_active)
        fresh = Client()
        login = fresh.post('/accounts/login/',{'company':self.a.slug,'username':'owner','password':'Control-Password-912!'})
        self.assertRedirects(login,'/accounts/company-deactivated/')
        platform.post(url,{'action':'activate'})
        self.assertEqual(owner_client.get('/academy/').status_code,302)
        self.assertEqual(fresh.post('/accounts/login/',{'company':self.a.slug,'username':'owner','password':'Control-Password-912!'}).status_code,302)

    def test_wrong_password_does_not_disclose_deactivated_company(self):
        self.a.is_active = False
        self.a.save()
        response = self.client.post('/accounts/login/',{'company':self.a.slug,'username':'owner','password':'WRONG'})
        self.assertEqual(response.status_code,200)
        self.assertNotContains(response,'Your company has been deactivated')

    def test_platform_workspace_is_protected_and_status_requires_csrf(self):
        platform = self.as_user(self.platform)
        platform.post('/accounts/platform-companies/1/status/',{'action':'deactivate'})
        self.assertTrue(Company.objects.get(pk=1).is_active)
        client = Client(enforce_csrf_checks=True)
        client.force_login(self.platform)
        self.assertEqual(client.post(f'/accounts/platform-companies/{self.a.pk}/status/',{'action':'deactivate'}).status_code,403)

    def test_existing_token_for_directly_disabled_company_gets_json_denial(self):
        token = Token.objects.create(user=self.owner)
        Company.objects.filter(pk=self.a.pk).update(is_active=False)
        response = Client(HTTP_AUTHORIZATION='Token '+token.key).get('/api/v1/products/')
        self.assertEqual(response.status_code,403)
        self.assertEqual(response.json()['code'],'company_deactivated')

    def test_company_email_has_html_text_and_system_sender_address(self):
        _, count = send_company_email(company=self.a,recipient='recipient@example.test',subject='Welcome',body='Hello from your business')
        self.assertEqual(count,1)
        self.assertIn('system@example.test',mail.outbox[0].from_email)
        self.assertIn('Config Alpha',mail.outbox[0].from_email)
        self.assertIn('Config Alpha',mail.outbox[0].alternatives[0].content)
        self.assertIn('Hello from your business',mail.outbox[0].body)

    @override_settings(PUBLIC_APP_URL='https://suite.example.test')
    def test_reset_email_is_company_branded_scoped_and_uses_public_origin(self):
        self.client.post('/accounts/password-reset/',{'email':self.owner.email})
        self.assertEqual(len(mail.outbox),2)
        email = next(message for message in mail.outbox if 'Config Alpha' in message.subject)
        self.assertIn('Config Alpha',email.subject)
        self.assertIn('Config Alpha',email.alternatives[0].content)
        self.assertIn('https://suite.example.test/accounts/password-reset/',email.body)
        self.assertNotIn('company=',email.body)
        self.assertNotIn('Config Bravo',email.body)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend',EMAIL_HOST='smtp.example.test')
    def test_explicit_smtp_test_command_can_be_tested_without_sending(self):
        with patch('apps.companies.management.commands.test_system_email.send_company_email',return_value=(object(),1)) as send:
            call_command('test_system_email',company=self.a.slug,to='test@example.test',stdout=StringIO())
        self.assertEqual(send.call_args.kwargs['company'],self.a)
        self.assertEqual(send.call_args.kwargs['recipient'],'test@example.test')

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend',EMAIL_HOST='smtp.example.test')
    def test_marketing_email_uses_smtp_and_never_the_legacy_email_api(self):
        from types import SimpleNamespace
        from functionalities.marketing.providers.smtp_email import send_email
        message = SimpleNamespace(company=self.a,destination='recipient@example.test',subject_snapshot='Hello',content_snapshot='Welcome',html_snapshot='')
        with patch('functionalities.marketing.providers.smtp_email.send_company_email',return_value=(SimpleNamespace(extra_headers={'Message-ID':'<test-message-id>'}),1)) as send:
            result = send_email(message)
        self.assertEqual(result.provider_id,'<test-message-id>')
        self.assertEqual(result.status,'accepted')
        self.assertEqual(send.call_args.kwargs['company'],self.a)

    @override_settings(EMAIL_BACKEND='django.core.mail.backends.smtp.EmailBackend',EMAIL_HOST='smtp.example.test')
    def test_smtp_error_does_not_persist_sensitive_server_details(self):
        from types import SimpleNamespace
        from functionalities.marketing.providers.smtp_email import send_email
        from functionalities.marketing.providers.base import ProviderError
        message = SimpleNamespace(company=self.a,destination='recipient@example.test',subject_snapshot='Hello',content_snapshot='Welcome',html_snapshot='')
        with patch('functionalities.marketing.providers.smtp_email.send_company_email',side_effect=RuntimeError('PRIVATE-server-detail')):
            with self.assertRaises(ProviderError) as result:
                send_email(message)
        self.assertNotIn('PRIVATE',str(result.exception))

    @override_settings(TWILIO_STATUS_CALLBACK_URL='https://suite.example.test/growth/webhooks/twilio/sms/')
    def test_sms_uses_company_keys_and_company_callback(self):
        from types import SimpleNamespace
        from functionalities.marketing.providers.twilio_sms import send_sms
        values = {'TWILIO_ACCOUNT_SID':'AC-ALPHA','TWILIO_API_KEY':'SK-ALPHA','TWILIO_API_SECRET':'SECRET-ALPHA','TWILIO_AUTH_TOKEN':'AUTH-ALPHA','TWILIO_SMS_FROM_NUMBER':'+15551234567'}
        with company_context(self.a):
            CompanyIntegration.objects.create(provider='twilio_sms',encrypted_settings=encrypt_values(self.a.pk,'twilio_sms',values))
            with patch('functionalities.marketing.providers.twilio_sms.Client') as provider:
                provider.return_value.messages.create.return_value = SimpleNamespace(sid='SM-ALPHA',status='accepted')
                send_sms(SimpleNamespace(destination='+27721234567',content_snapshot='Company message',company_id=self.a.pk,company=self.a))
        provider.assert_called_once_with('SK-ALPHA','SECRET-ALPHA',account_sid='AC-ALPHA')
        self.assertIn('company=config-alpha',provider.return_value.messages.create.call_args.kwargs['status_callback'])

    def test_disabled_company_cannot_dispatch_scheduled_messages(self):
        from apps.marketing.models import OutboundMessage
        from functionalities.marketing.dispatch import dispatch_message
        with company_context(self.a):
            message = OutboundMessage.objects.create(channel='email',destination='recipient@example.test',subject_snapshot='Test',content_snapshot='Hello',created_by=self.owner)
            self.a.is_active = False
            self.a.save()
            with patch.dict('functionalities.marketing.dispatch.PROVIDERS',{'email':('smtp_email',lambda message: self.fail('Disabled company reached provider'))}):
                result = dispatch_message(message.pk)
        self.assertEqual(result.status,'failed')

    def test_platform_signature_cannot_update_another_company_callback(self):
        from twilio.request_validator import RequestValidator
        from apps.marketing.models import OutboundMessage
        with company_context(self.b):
            message = OutboundMessage.objects.create(channel='sms',destination='+27721234567',content_snapshot='Hello',created_by=self.other,status='accepted',provider='twilio_sms',provider_message_id='SM-BRAVO-PRIVATE')
        path = '/growth/webhooks/twilio/sms/'
        payload = {'MessageSid':message.provider_message_id,'MessageStatus':'delivered'}
        signature = RequestValidator('PLATFORM-AUTH').compute_signature('http://testserver'+path,payload)
        with override_settings(TWILIO_AUTH_TOKEN='PLATFORM-AUTH'):
            self.assertEqual(self.client.post(path,payload,HTTP_X_TWILIO_SIGNATURE=signature).status_code,204)
        message.refresh_from_db()
        self.assertEqual(message.status,'accepted')
