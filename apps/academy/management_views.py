import csv
import io
from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction, IntegrityError, OperationalError
from django.utils import timezone

from django.http import HttpResponse
from rest_framework import status, viewsets
from rest_framework.decorators import action
from rest_framework.response import Response

from .funding_import import FUNDING_CSV_HEADERS, import_funding_csv
from .event_import import EVENT_CSV_HEADERS, import_events_csv
from .management_serializers import *
from .management_services import safe_remove
from .models import *
from .permissions import IsAcademyManager, IsCompanyEventManager


class SafeDestroyModelViewSet(viewsets.ModelViewSet):
    permission_classes = [IsAcademyManager]
    pagination_class = None

    def destroy(self, request, *args, **kwargs):
        instance = self.get_object()
        result = safe_remove(instance)
        if result.action == 'deleted':
            return Response(status=status.HTTP_204_NO_CONTENT)
        return Response({'action': result.action, 'item': self.get_serializer(result.instance).data})


class CourseCategoryManagementViewSet(SafeDestroyModelViewSet):
    queryset = CourseCategory.objects.all(); serializer_class = CourseCategoryManagementSerializer
class CourseLevelManagementViewSet(SafeDestroyModelViewSet):
    queryset = CourseLevel.objects.all(); serializer_class = CourseLevelManagementSerializer
class LearningPathManagementViewSet(SafeDestroyModelViewSet):
    queryset = LearningPath.objects.all(); serializer_class = LearningPathManagementSerializer
class CourseManagementViewSet(SafeDestroyModelViewSet):
    queryset = Course.objects.select_related('path', 'category', 'level_config').all(); serializer_class = CourseManagementSerializer
class CourseModuleManagementViewSet(SafeDestroyModelViewSet):
    serializer_class = CourseModuleManagementSerializer
    def get_queryset(self):
        qs = CourseModule.objects.select_related('course').all()
        return qs.filter(course_id=self.request.query_params['course']) if self.request.query_params.get('course') else qs
class ResourceCategoryManagementViewSet(SafeDestroyModelViewSet):
    queryset = AcademyResourceCategory.objects.all(); serializer_class = ResourceCategoryManagementSerializer
class AcademyResourceManagementViewSet(SafeDestroyModelViewSet):
    queryset = AcademyResource.objects.select_related('category').all(); serializer_class = AcademyResourceManagementSerializer
class DiagnosticCategoryManagementViewSet(SafeDestroyModelViewSet):
    queryset = DiagnosticCategory.objects.all(); serializer_class = DiagnosticCategoryManagementSerializer
class DiagnosticManagementViewSet(SafeDestroyModelViewSet):
    queryset = Diagnostic.objects.all(); serializer_class = DiagnosticManagementSerializer
class DiagnosticQuestionManagementViewSet(SafeDestroyModelViewSet):
    serializer_class = DiagnosticQuestionManagementSerializer
    def get_queryset(self):
        qs = DiagnosticQuestion.objects.select_related('diagnostic', 'category').all()
        return qs.filter(diagnostic_id=self.request.query_params['diagnostic']) if self.request.query_params.get('diagnostic') else qs
class DiagnosticOptionManagementViewSet(SafeDestroyModelViewSet):
    serializer_class = DiagnosticOptionManagementSerializer
    def get_queryset(self):
        qs = DiagnosticOption.objects.select_related('question').all()
        return qs.filter(question_id=self.request.query_params['question']) if self.request.query_params.get('question') else qs
class DiagnosticRecommendationManagementViewSet(SafeDestroyModelViewSet):
    serializer_class = DiagnosticRecommendationManagementSerializer
    def get_queryset(self):
        qs = DiagnosticRecommendation.objects.select_related('diagnostic', 'category', 'course').all()
        return qs.filter(diagnostic_id=self.request.query_params['diagnostic']) if self.request.query_params.get('diagnostic') else qs
class OpportunityCategoryManagementViewSet(SafeDestroyModelViewSet):
    queryset = OpportunityCategory.objects.all(); serializer_class = OpportunityCategoryManagementSerializer


class FundingOpportunityManagementViewSet(SafeDestroyModelViewSet):
    queryset = FundingOpportunity.objects.select_related('category').all(); serializer_class = FundingOpportunityManagementSerializer

    @action(detail=False, methods=['get'], url_path='csv-template')
    def csv_template(self, request):
        output = io.StringIO(); csv.writer(output).writerow(FUNDING_CSV_HEADERS)
        response = HttpResponse(output.getvalue(), content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="funding-opportunities-template.csv"'
        return response

    def _import_response(self, request, commit):
        upload = request.FILES.get('file')
        if not upload:
            return Response({'file': ['Choose a CSV file.']}, status=status.HTTP_400_BAD_REQUEST)
        result = import_funding_csv(upload, commit=commit)
        code = status.HTTP_200_OK if result.is_valid else status.HTTP_400_BAD_REQUEST
        rows = [{key: str(value) if value is not None else '' for key, value in row.items()} for row in result.rows]
        return Response({'rows': rows, 'errors': result.errors, 'imported': result.imported, 'is_valid': result.is_valid}, status=code)

    @action(detail=False, methods=['post'], url_path='preview-csv')
    def preview_csv(self, request): return self._import_response(request, False)
    @action(detail=False, methods=['post'], url_path='import-csv')
    def import_csv(self, request): return self._import_response(request, True)


class EventCategoryManagementViewSet(SafeDestroyModelViewSet):
    queryset = EventCategory.objects.all(); serializer_class = EventCategoryManagementSerializer
class AcademyEventManagementViewSet(SafeDestroyModelViewSet):
    permission_classes = [IsCompanyEventManager]
    def get_queryset(self):
        return AcademyEvent.objects.filter(company_id=self.request.user.company_id).select_related('category')
    def perform_create(self, serializer):
        serializer.save(company_id=self.request.user.company_id)

    queryset = AcademyEvent.objects.select_related('category').all(); serializer_class = AcademyEventManagementSerializer

    @action(detail=False, methods=['get'], url_path='csv-template')
    def csv_template(self, request):
        output = io.StringIO()
        csv.writer(output).writerow(EVENT_CSV_HEADERS)
        response = HttpResponse(output.getvalue(), content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="events-template.csv"'
        return response

    def _import_response(self, request, commit):
        upload = request.FILES.get('file')
        if not upload:
            return Response({'file': ['Choose a CSV file.']}, status=400)
        result = import_events_csv(upload, commit=commit, company_id=request.user.company_id)
        return Response({'rows': result.rows, 'errors': result.errors,
                         'imported': result.imported, 'is_valid': result.is_valid},
                        status=200 if result.is_valid else 400)

    @action(detail=False, methods=['post'], url_path='preview-csv')
    def preview_csv(self, request):
        return self._import_response(request, False)

    @action(detail=False, methods=['post'], url_path='import-csv')
    def import_csv(self, request):
        return self._import_response(request, True)
class MentorProfileManagementViewSet(SafeDestroyModelViewSet):
    http_method_names = ['get', 'post', 'patch', 'delete', 'head', 'options']
    queryset = MentorProfile.objects.select_related('user').all(); serializer_class = MentorProfileManagementSerializer

    def get_queryset(self):
        from django.db.models import Count, Q
        return super().get_queryset().annotate(future_slots=Count('slots', filter=Q(slots__is_published=True, slots__starts_at__gt=timezone.now())))

    def create(self, request, *args, **kwargs):
        return Response({'detail': 'Use Add mentor to invite a mentor to create their own password.'}, status=405)

    @action(detail=False, methods=['get'])
    def onboarding(self, request):
        from apps.companies.models import EmailNotification
        invitations = list(MentorInvitation.objects.select_related('invited_by').order_by('-created_at')[:100])
        result = []
        for invitation in invitations:
            prefix = f'mentor-invitation:{invitation.pk}'
            from django.db.models import Q
            email = EmailNotification.all_companies.filter(Q(event_key=prefix) | Q(event_key__startswith=prefix+':')).order_by('-created_at').first()
            current = 'expired' if invitation.status == 'pending' and invitation.expires_at <= timezone.now() else invitation.status
            result.append({'id': invitation.pk, 'name': invitation.name, 'email': invitation.email,
                'status': current, 'expires_at': invitation.expires_at, 'mentor_id': invitation.mentor_id,
                'email_status': email.status if email else 'not_queued'})
        return Response({'invitations': result, 'mail': {
            'smtp_configured': settings.EMAIL_BACKEND == 'django.core.mail.backends.smtp.EmailBackend' and bool(settings.EMAIL_HOST),
            'transactional_enabled': settings.TRANSACTIONAL_EMAILS_ENABLED,
            'public_https_origin': settings.PUBLIC_APP_URL.startswith('https://'),
        }})

    @action(detail=False, methods=['post'])
    def invite(self, request):
        from .matching_forms import InviteMentorForm
        from .mentor_invitations import invite_mentor
        from apps.accounts.verification import verification_origin
        form = InviteMentorForm(request.data)
        if not form.is_valid():
            return Response(form.errors, status=400)
        try:
            invitation = invite_mentor(form.cleaned_data, request.user, verification_origin(request))
        except (ValidationError, IntegrityError):
            return Response({'detail': 'This mentor already has an open invitation. Review the invitation list.'}, status=400)
        except OperationalError as exc:
            if 'locked' not in str(exc).lower():
                raise
            return Response({'detail': 'The invitation list is being updated. Refresh and retry.'}, status=409)
        return Response({'id': invitation.pk, 'status': invitation.status, 'detail': 'Invitation saved. Check its email delivery status below.'}, status=201)

    @action(detail=False, methods=['get'], url_path='csv-template')
    def mentor_csv_template(self, request):
        output = io.StringIO()
        csv.writer(output).writerow(['name','email','biography','mentor_type','industry_sector','academic_discipline','experience','years_of_experience','technical_expertise','location','latitude','longitude'])
        response = HttpResponse(output.getvalue(), content_type='text/csv')
        response['Content-Disposition'] = 'attachment; filename="mentors-template.csv"'
        return response

    @action(detail=False, methods=['post'], url_path='import-csv')
    def import_mentors(self, request):
        from .matching_forms import InviteMentorForm
        from .mentor_invitations import invite_mentor
        from apps.accounts.verification import verification_origin
        upload = request.FILES.get('file')
        if not upload or upload.size > 2*1024*1024:
            return Response({'detail': 'Choose a UTF-8 CSV up to 2 MB.'}, status=400)
        try:
            rows = list(csv.DictReader(io.StringIO(upload.read().decode('utf-8-sig'))))
            if not 1 <= len(rows) <= 500:
                raise ValidationError('Choose a CSV with 1 to 500 mentors.')
            forms, seen = [], set()
            for number, row in enumerate(rows, 2):
                form = InviteMentorForm(row)
                if not form.is_valid():
                    raise ValidationError(f'Row {number}: {form.errors.as_text()}')
                email = form.cleaned_data['email']
                if email in seen:
                    raise ValidationError(f'Row {number}: duplicate mentor email.')
                seen.add(email)
                forms.append(form)
            with transaction.atomic():
                for form in forms:
                    invite_mentor(form.cleaned_data, request.user, verification_origin(request))
        except (ValidationError, UnicodeDecodeError, csv.Error, IntegrityError) as exc:
            detail = ' '.join(exc.messages) if isinstance(exc, ValidationError) else 'Check the CSV encoding, format or existing invitations.'
            return Response({'detail': detail}, status=400)
        return Response({'imported': len(forms), 'detail': 'Invitations saved. Review their email status below.'}, status=201)

    @action(detail=False, methods=['post'], url_path='resend-invitation')
    def resend_invitation(self, request):
        from .mentor_invitations import resend_mentor_invitation
        from apps.accounts.verification import verification_origin
        try:
            resend_mentor_invitation(int(request.data.get('invitation_id')), verification_origin(request))
        except (TypeError, ValueError, MentorInvitation.DoesNotExist):
            return Response({'detail': 'Choose an existing invitation.'}, status=400)
        except ValidationError as exc:
            return Response({'detail': ' '.join(exc.messages)}, status=400)
        return Response({'detail': 'A fresh invitation was queued. The previous link is no longer valid.'})
class ForumCategoryManagementViewSet(SafeDestroyModelViewSet):
    queryset = ForumCategory.objects.all(); serializer_class = ForumCategoryManagementSerializer
class ForumPostManagementViewSet(SafeDestroyModelViewSet):
    queryset = ForumPost.objects.select_related('author', 'category').all(); serializer_class = ForumPostModerationSerializer
    http_method_names = ['get', 'patch', 'delete', 'head', 'options']
