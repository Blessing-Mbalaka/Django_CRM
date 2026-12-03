from django import forms
from .integrations import PROVIDERS


class IntegrationForm(forms.Form):
    enabled = forms.BooleanField(required=False, initial=True, label='Enable this integration')

    def __init__(self, *args, provider, **kwargs):
        super().__init__(*args, **kwargs)
        for key in PROVIDERS[provider][1]:
            self.fields[key] = forms.CharField(label=key.replace('_',' ').title(),required=False,max_length=4096,
                widget=forms.PasswordInput(render_value=False,attrs={'autocomplete':'new-password','class':'form-control'}),
                help_text='Leave blank to keep the saved value. Saved values are never displayed.')
        self.fields['clear_credentials'] = forms.BooleanField(required=False,label='Remove all saved credentials for this integration')

    def clean(self):
        data = super().clean()
        for key,value in data.items():
            if isinstance(value,str) and ('\r' in value or '\n' in value):
                self.add_error(key,'Enter a single-line value.')
        return data
