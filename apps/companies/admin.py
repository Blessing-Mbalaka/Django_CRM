from django.contrib import admin
from .models import Company
from apps.accounts.models import CompanyToolAccess
from apps.accounts.access_policy import TOOLS
from django import forms


class EntitlementForm(forms.ModelForm):
    tool = forms.ChoiceField(choices=list(TOOLS.items()))
    class Meta:
        model = CompanyToolAccess
        fields = ['tool', 'level']


class EntitlementInline(admin.TabularInline):
    model = CompanyToolAccess
    form = EntitlementForm
    extra = 1



@admin.register(Company)
class CompanyAdmin(admin.ModelAdmin):
    inlines = [EntitlementInline]
    list_display = ('name', 'slug', 'email', 'is_active')
    readonly_fields = ('slug', 'is_original', 'created_at')

    def has_module_permission(self, request):
        return request.user.is_superuser and request.user.company.is_original

    def has_view_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_change_permission(self, request, obj=None):
        return self.has_module_permission(request)

    def has_add_permission(self, request):
        return False

    def has_delete_permission(self, request, obj=None):
        return False
