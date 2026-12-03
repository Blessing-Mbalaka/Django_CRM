from pathlib import Path

detail = "['kind', 'all_day', 'event_type', 'city_area', 'full_address', 'relevant_sectors', 'recommended_stage', 'recommended_participation', 'organiser', 'contact_person', 'contact_email', 'phone', 'registration_deadline', 'date_venue_status', 'priority', 'selection_notes', 'official_urls', 'source_reference']"
for name, end in [('management_serializers.py', "'registration_url', 'is_published']"), ('serializers.py', "'registration_url', 'is_registered']")]:
    p=Path('apps/academy')/name
    s=p.read_text(encoding='utf-8')
    assert end in s
    s=s.replace(end,end+' + '+detail,1)
    p.write_text(s,encoding='utf-8')
p=Path('static/sme/academy/js/academy-admin-schema.js')
s=p.read_text(encoding='utf-8')
fields="text('kind','Calendar type: external / internal / milestone'),bool('all_day','All day'),"+','.join("text('%s','%s',{type:'textarea'})"%(f,f.replace('_',' ').capitalize()) for f in ['event_type','city_area','full_address','relevant_sectors','recommended_stage','recommended_participation','organiser','contact_person','contact_email','phone','registration_deadline','date_venue_status','priority','selection_notes','official_urls'])
s=s.replace("events: { label: 'Events & webinars', group: 'Events', fields: [", "events: { label: 'Events calendar', group: 'Events', fields: ["+fields+',')
p.write_text(s,encoding='utf-8')
p=Path('static/sme/academy/js/academy-admin.js'); s=p.read_text(encoding='utf-8')
s=s.replace("function openFundingImport() {\n    currentEntity = 'funding';", "function openFundingImport(entity = 'funding') {\n    currentEntity = entity;")
s=s.replace("title.textContent = 'Import funding opportunities';", "title.textContent = currentEntity === 'events' ? 'Import events' : 'Import funding opportunities';")
s=s.replace('Funding CSV file','CSV file').replace('${config.endpoints.funding}csv-template/', '${config.endpoints[currentEntity]}csv-template/')
s=s.replace("csv.hidden = entityKey !== 'funding';", "{ csv.hidden = !['funding','events'].includes(entityKey); csv.textContent = entityKey === 'events' ? 'Import events CSV' : 'Import funding CSV'; }")
s=s.replace('return openFundingImport();', 'return openFundingImport(currentEntity);')
s=s.replace('${config.endpoints.funding}${csvValidated', '${config.endpoints[currentEntity]}${csvValidated')
s=s.replace("await select('funding');", 'await select(currentEntity);')
s=s.replace("csvValidated = true; errorsRoot.hidden", "csvValidated = true; form.elements.funding_csv.disabled = true; errorsRoot.hidden")
s=s.replace("`${result.rows.length} valid row(s). Review complete; choose Import to save them.`", "`${result.rows.length} valid row(s): ${result.rows.map(row => row.title || row.slug).join('; ')}. Choose Import to save.`")
p.write_text(s,encoding='utf-8')
