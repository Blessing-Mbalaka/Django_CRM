import ast
import csv
import json
from pathlib import Path
from datetime import date
from openpyxl import load_workbook

root=Path('.events-transfer/unpacked/SME_EVENTS-main')
workbook=load_workbook(root/'Gauteng_SME_Events_Showcase_Master_Programme_2027.xlsx', data_only=True)
items=[]
def rows(sheet):
    values=list(workbook[sheet].values)
    return [dict(zip(values[3], r)) for r in values[4:]]
def text(value):
    return '' if value is None else str(value).strip()
def add(title,start,end,kind,**fields):
    if not title or not start:
        raise ValueError(f'Missing title/date: {title}')
    fields.update(title=text(title), starts_at=start.strftime('%Y-%m-%dT00:00:00+02:00'),
                  ends_at=(end or start).strftime('%Y-%m-%dT23:59:59+02:00'), kind=kind, all_day=True,
                  is_published=True, source_reference='SME_EVENTS-main / 2027 programme workbook')
    items.append(fields)
mapping={'event_type':'Event Type','city_area':'City / Area','venue':'Venue','full_address':'Full Physical Venue Address',
'relevant_sectors':'Relevant SME Sectors','recommended_stage':'Recommended SME Stage / Readiness',
'recommended_participation':'Recommended Participation','organiser':'Organiser','contact_person':'Who to Contact',
'contact_email':'Email / Contact Route','phone':'Phone','registration_deadline':'Registration / Deadline',
'date_venue_status':'Date / Venue Status','priority':'Priority','selection_notes':'Selection Notes / Cautions','official_urls':'Official Event Source URL'}
for row in rows('2027 Event Database'):
    if row.get('Event'):
        add(row['Event'],row['Start Date'],row['End Date'],'external',**{k:text(row.get(v)) for k,v in mapping.items()})
for row in rows('Internal Showcases'):
    if row.get('Internal Event / Activity'):
        add(row['Internal Event / Activity'],row['Proposed Date'],None,'internal',
            event_type=text(row.get('Format')),description=text(row.get('Purpose / Expected Value')),
            relevant_sectors=text(row.get('SME Profile / Sector Focus')),organiser=text(row.get('Lead Owner')),
            venue=text(row.get('Location / Venue')),date_venue_status=text(row.get('Status')),
            selection_notes='\n'.join(f'{key}: {text(row.get(key))}' for key in ['Invitees / Stakeholders','Expected Outputs','Success Measure']))
for row in rows('Events Calendar & Milestones'):
    if row.get('Activity / Event') and row.get('Type') not in ('External event','Proposed internal event'):
        add(row['Activity / Event'],row['Start Date'],row['End Date'],'milestone',event_type=text(row.get('Type')),
            venue=text(row.get('Location / Venue')),organiser=text(row.get('Owner')),registration_deadline=text(row.get('Registration / Deadline')),
            date_venue_status=text(row.get('Status')),description=text(row.get('Milestone / Action Required')),
            contact_person=text(row.get('Contact / Resource')),selection_notes=text(row.get('Source URL / Notes')))
# Suggested showcases are explicit source records, kept visibly proposed.
module=ast.parse((root/'showcase/views.py').read_text(encoding='utf-8'))
node=next(n for n in module.body if isinstance(n,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='SUGGESTED_INTERNAL_SHOWCASES' for t in n.targets))
suggestions=eval(compile(ast.Expression(node.value),'<source showcases>','eval'),{'__builtins__':{},'date':date})
for row in suggestions:
    add(row['title'],row['proposed_date'],None,'internal',event_type=row['event_format'],description=row['purpose'],
        relevant_sectors=row['sme_focus'],organiser=row['lead_owner'],venue=row['location'],date_venue_status=row['status'],
        selection_notes='\n'.join(f'{k.replace("_"," ").capitalize()}: {row[k]}' for k in ['invitees','expected_outputs','success_measure']))
output=Path('apps/academy/data'); output.mkdir(exist_ok=True)
(output/'programme_events_2027.json').write_text(json.dumps(items,ensure_ascii=False,indent=2),encoding='utf-8')
print('Extracted',len(items),'events:',{k:sum(r['kind']==k for r in items) for k in ['external','internal','milestone']})
