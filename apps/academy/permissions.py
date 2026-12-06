from rest_framework.permissions import BasePermission
from apps.accounts.access_policy import can_manage_tool

def is_academy_manager(user):
    return bool(user and user.is_authenticated and user.is_superuser)

class IsAcademyManager(BasePermission):
    message = 'Platform administrator access is required.'
    def has_permission(self, request, view):
        return is_academy_manager(request.user)

class IsCompanyEventManager(BasePermission):
    message = 'Company event management access is required.'
    def has_permission(self, request, view):
        user = request.user
        return bool(user.is_authenticated and can_manage_tool(user, 'academy') and
                    (user.is_superuser or user.role in ('admin', 'dean')))
