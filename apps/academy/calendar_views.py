import calendar
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo
from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db import OperationalError, IntegrityError
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods
from .models import MentorProfile, MentorAvailability, MentorshipBooking
from .scheduling import publish_slot, withdraw_slot, ACTIVE

SAST = ZoneInfo('Africa/Johannesburg')


class AvailabilityForm(forms.Form):
    date = forms.DateField(widget=forms.DateInput(attrs={'type':'date','class':'form-control'}))
    time = forms.TimeField(label='Start time (SAST)',widget=forms.TimeInput(attrs={'type':'time','class':'form-control'}))
    duration = forms.TypedChoiceField(label='Session length',coerce=int,choices=[(30,'30 minutes'),(60,'1 hour'),(90,'1 hour 30 minutes'),(120,'2 hours')],widget=forms.Select(attrs={'class':'form-select'}))


@login_required
@require_http_methods(['GET','POST'])
def mentor_calendar(request):
    mentor = get_object_or_404(MentorProfile,user=request.user)
    today = timezone.localdate(timezone=SAST)
    try:
        selected = date.fromisoformat(request.GET.get('date',today.isoformat()))
        if abs((selected-today).days)>730: raise ValueError
    except ValueError:
        selected=today
    form=AvailabilityForm(request.POST if request.method=='POST' else None,
        initial={'date':selected,'time':'09:00','duration':60})
    if request.method=='POST':
        try:
            if request.POST.get('action')=='withdraw':
                withdraw_slot(mentor,request.POST.get('slot'))
                messages.success(request,'Availability withdrawn. Booking history is retained.')
                return redirect(reverse('academy:mentor_calendar')+'?date='+selected.isoformat())
            if form.is_valid():
                selected=form.cleaned_data['date']
                starts=datetime.combine(selected,form.cleaned_data['time'],tzinfo=SAST)
                publish_slot(mentor,starts,starts+timedelta(minutes=form.cleaned_data['duration']))
                messages.success(request,'Availability saved. Approved, visible mentors can now receive bookings for this slot.')
                return redirect(reverse('academy:mentor_calendar')+'?date='+selected.isoformat())
        except ValidationError as exc:
            form.add_error(None,exc)
        except (ValueError,TypeError):
            form.add_error(None,'Choose a valid slot from your calendar.')
        except IntegrityError:
            form.add_error(None,'That slot was just updated. Refresh the calendar and try again.')
        except OperationalError as exc:
            if 'locked' not in str(exc).lower(): raise
            form.add_error(None,'The calendar is being updated. Please refresh and try again.')
    first=selected.replace(day=1)
    next_month=(first+timedelta(days=32)).replace(day=1)
    previous=(first-timedelta(days=1)).replace(day=1)
    starts=datetime.combine(first,time.min,tzinfo=SAST)
    ends=datetime.combine(next_month,time.min,tzinfo=SAST)
    slots=list(MentorAvailability.objects.filter(mentor=mentor,starts_at__gte=starts,starts_at__lt=ends))
    reserved=set(MentorshipBooking.all_companies.filter(mentor=mentor,status__in=ACTIVE,slot__in=slots).values_list('slot_id',flat=True))
    counts={}
    rows=[]
    for slot in slots:
        local=timezone.localtime(slot.starts_at,SAST)
        if slot.is_published or slot.pk in reserved:
            counts[local.date()]=counts.get(local.date(),0)+1
        if local.date()==selected and (slot.is_published or slot.pk in reserved):
            rows.append({'slot':slot,'reserved':slot.pk in reserved,'past':slot.starts_at<=timezone.now(),
                         'next_day':timezone.localtime(slot.ends_at,SAST).date()!=local.date()})
    weeks=[]
    for week in calendar.Calendar().monthdatescalendar(first.year,first.month):
        weeks.append([{'date':d,'current':d.month==first.month,'selected':d==selected,'today':d==today,'count':counts.get(d,0)} for d in week])
    return render(request,'academy/mentor_calendar.html',{'mentor':mentor,'form':form,'selected':selected,
        'month':first,'previous':previous,'next_month':next_month,'weeks':weeks,'slots':rows})
