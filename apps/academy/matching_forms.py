from django import forms
from .models import MentorProfile, MentorMatchingWeights
from apps.companies.models import Company

SME_FIELDS = ['industry', 'years_of_operation', 'interests', 'location', 'latitude', 'longitude']
MENTOR_FIELDS = ['mentor_type', 'industry_sector', 'academic_discipline', 'experience', 'years_of_experience', 'technical_expertise', 'location', 'latitude', 'longitude']


class LocationFields(forms.Form):
    location = forms.CharField(max_length=200, required=False, label='City / area')
    latitude = forms.FloatField(required=False, min_value=-90, max_value=90)
    longitude = forms.FloatField(required=False, min_value=-180, max_value=180)

    def clean(self):
        data = super().clean()
        if ('latitude' not in self.errors and 'longitude' not in self.errors and
                (data.get('latitude') is None) != (data.get('longitude') is None)):
            raise forms.ValidationError('Provide both latitude and longitude, or leave both blank.')
        return data


class SMEMatchingFields(LocationFields):
    years_of_operation = forms.IntegerField(required=False, min_value=0)
    interests = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 3}), label='Mentoring interests / support needed')


class MentorMatchingFields(LocationFields):
    def clean_mentor_type(self):
        return self.cleaned_data.get('mentor_type') or 'industry'

    mentor_type = forms.ChoiceField(required=False, choices=[('industry', 'Industry mentor'), ('academic', 'Academic mentor')], initial='industry')
    industry_sector = forms.CharField(max_length=200, required=False)
    academic_discipline = forms.CharField(max_length=200, required=False)
    experience = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 3}))
    years_of_experience = forms.IntegerField(required=False, min_value=0)
    technical_expertise = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 3}))


class StyledModelForm(forms.ModelForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'


class SMEProfileForm(SMEMatchingFields, StyledModelForm):
    class Meta:
        model = Company
        fields = SME_FIELDS


class MentorMatchingProfileForm(MentorMatchingFields, StyledModelForm):
    class Meta:
        model = MentorProfile
        fields = ['expertise', 'industries', 'biography'] + MENTOR_FIELDS + ['is_available']


class MatchingWeightsForm(StyledModelForm):
    class Meta:
        model = MentorMatchingWeights
        fields = ['sector', 'expertise', 'location']


class InviteMentorForm(MentorMatchingFields):
    name = forms.CharField(max_length=200)
    email = forms.EmailField()
    biography = forms.CharField(required=False, widget=forms.Textarea(attrs={'rows': 4}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            field.widget.attrs['class'] = 'form-control'

    def clean_email(self):
        from apps.accounts.models import User
        email = self.cleaned_data['email'].strip().casefold()
        if User.all_companies.filter(mentor_profile__isnull=False, email__iexact=email).exists():
            raise forms.ValidationError('This mentor already has an account. Manage their existing profile.')
        return email
