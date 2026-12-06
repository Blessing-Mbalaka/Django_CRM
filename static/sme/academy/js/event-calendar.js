(function () {
  'use strict';
  const labels = {external:'External event', internal:'Internal showcase', milestone:'Milestone'};
  const state = {date:null, view:'month', listYear:'all', kind:'all', query:'', events:[]};
  let mountVersion = 0;
  const esc = value => String(value ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const dayKey = value => value ? new Intl.DateTimeFormat('en-CA', {timeZone:'Africa/Johannesburg',year:'numeric',month:'2-digit',day:'2-digit'}).format(new Date(value)) : '';
  const key = date => `${date.getFullYear()}-${String(date.getMonth()+1).padStart(2,'0')}-${String(date.getDate()).padStart(2,'0')}`;
  const fromKey = value => new Date(value+'T12:00:00');
  const dateText = value => value ? new Intl.DateTimeFormat('en-ZA',{dateStyle:'medium',timeZone:'Africa/Johannesburg'}).format(new Date(value)) : 'Date to be confirmed';
  const timeText = value => new Intl.DateTimeFormat('en-ZA',{hour:'2-digit',minute:'2-digit',timeZone:'Africa/Johannesburg'}).format(new Date(value));
  const safeUrl = value => { try { const u = new URL(value); return ['https:','http:'].includes(u.protocol) ? u.href : ''; } catch (_) { return ''; } };
  const selected = () => state.events.filter(e => (state.kind==='all' || e.kind===state.kind) && [e.title,e.venue,e.city_area,e.relevant_sectors,e.event_type,e.organiser].join(' ').toLowerCase().includes(state.query.toLowerCase()));
  const occurs = (event, day) => dayKey(event.starts_at)<=day && dayKey(event.ends_at || event.starts_at)>=day;
  const overlapsYear = (event, year) => dayKey(event.starts_at)<=`${year}-12-31` && dayKey(event.ends_at || event.starts_at)>=`${year}-01-01`;
  function availableYears() {
    const years = new Set();
    for (const event of state.events) {
      const first = Number(dayKey(event.starts_at).slice(0,4));
      const last = Number(dayKey(event.ends_at || event.starts_at).slice(0,4));
      if (first && last) for (let year=first;year<=last;year++) years.add(year);
    }
    if (state.listYear!=='all') years.add(Number(state.listYear));
    return [...years].sort((a,b)=>a-b);
  }
  const chip = e => `<button type="button" class="event-chip ${esc(e.kind || 'external')}" data-event-detail="${esc(e.slug)}" title="${esc(e.title)}">${e.all_day?'':`<small>${esc(timeText(e.starts_at))}</small> `}${esc(e.title)}</button>`;

  function markup() {
    return `<section class="banner event-banner"><div class="banner-copy"><span class="eyebrow">CONNECT · SHOWCASE · GROW</span><h2>Your next opportunity starts here.</h2><p>Explore business events, showcases and programme milestones in one shared calendar for all companies.</p></div><div class="event-banner-mark" aria-hidden="true">31</div></section>
      <div id="eventCalendarWorkspace" aria-live="polite"><p class="panel">Loading event directory…</p></div>`;
  }
  function paint() {
    const host = document.getElementById('eventCalendarWorkspace'); if (!host) return;
    const items = selected(), date=state.date;
    const list = state.listYear==='all' ? items : items.filter(e=>overlapsYear(e,state.listYear));
    const title = state.view==='list' ? (state.listYear==='all' ? 'All programme dates' : `${state.listYear} programme`) : date.toLocaleDateString('en-ZA',{month:'long',year:'numeric'});
    const yearControl = state.view==='list' ? `<label for="eventYear">Year</label><select id="eventYear" aria-label="Calendar year"><option value="all" ${state.listYear==='all'?'selected':''}>All years (${items.length})</option>${availableYears().map(year=>`<option value="${year}" ${String(year)===state.listYear?'selected':''}>${year} (${items.filter(e=>overlapsYear(e,year)).length})</option>`).join('')}</select>` : '';
    host.innerHTML = `<div class="event-summary">${Object.entries(labels).map(([kind,label])=>`<button type="button" class="panel event-summary-item ${kind}" data-event-kind="${kind}" aria-pressed="${state.kind===kind}"><strong>${state.events.filter(e=>e.kind===kind).length}</strong><span>${esc(label)}s</span></button>`).join('')}</div>
      <section class="panel event-calendar-panel"><div class="event-toolbar"><div><h2>${esc(title)}</h2><p class="muted">Dates and times shown in SAST. Click an item for details.</p></div><div class="event-calendar-actions">${window.AcademyAdmin?.canManageEvents?'<button class="btn" data-event-add>Add event</button><button class="btn secondary" data-event-import>Import CSV</button>':''}</div></div>
      <div class="event-toolbar"><div class="event-controls"><button class="btn secondary" data-event-move="-1" aria-label="Previous period">‹</button><button class="btn secondary" data-event-today>Today</button><button class="btn secondary" data-event-move="1" aria-label="Next period">›</button><input id="eventJump" type="month" aria-label="Jump to month" value="${key(date).slice(0,7)}">${yearControl}</div><div class="event-controls">${['month','week','list'].map(view=>`<button class="btn ${state.view===view?'':'secondary'}" data-event-view="${view}" aria-pressed="${state.view===view}">${view==='list'?'Year list':view[0].toUpperCase()+view.slice(1)}</button>`).join('')}<button class="btn secondary" data-event-show-all>Show all dates</button></div></div>
      <div class="event-filters"><input id="eventSearch" type="search" placeholder="Search events, sectors or places…" aria-label="Search events" value="${esc(state.query)}"><select id="eventKind" aria-label="Event type"><option value="all">All calendar items</option>${Object.entries(labels).map(([k,l])=>`<option value="${k}" ${state.kind===k?'selected':''}>${esc(l)}s</option>`).join('')}</select><span class="muted" id="eventMatchCount">${state.view==='list'?`Showing ${list.length} of ${items.length} matching entries`:`${items.length} matching entries across all years`}</span></div>
      <div class="event-legend">${Object.entries(labels).map(([k,l])=>`<span class="${k}">${esc(l)}</span>`).join('')}</div><div id="eventCalendarBody"></div>
      <p class="muted event-source-note">Proposed dates and venues remain subject to organiser confirmation. Open an event to review its status and official sources.</p></section>`;
    const body = host.querySelector('#eventCalendarBody');
    if (state.view==='list') {
      body.innerHTML = list.map(e=>`<article class="event-list-row"><div><strong>${esc(dateText(e.starts_at))}</strong>${e.ends_at && dayKey(e.ends_at)!==dayKey(e.starts_at)?`<br><small>to ${esc(dateText(e.ends_at))}</small>`:''}</div><div>${chip(e)}<small>${esc([e.venue,e.city_area].filter(Boolean).join(' · '))}</small></div><span class="badge">${esc(e.date_venue_status || labels[e.kind] || 'Event')}</span></article>`).join('') || '<p class="empty">No matching events. Change the filters or year, or choose Show all dates.</p>';
    } else {
      const start = new Date(date.getFullYear(), date.getMonth(), state.view==='week'?date.getDate():1,12);
      start.setDate(start.getDate()-(start.getDay()+6)%7);
      const count = state.view==='week'?7:Math.ceil(((new Date(date.getFullYear(),date.getMonth(),1).getDay()+6)%7+new Date(date.getFullYear(),date.getMonth()+1,0).getDate())/7)*7;
      let cells=['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map(d=>`<div class="event-weekday">${d}</div>`).join('');
      let visibleCount=0;
      for(let i=0;i<count;i++) {
        const d=new Date(start);d.setDate(d.getDate()+i);const day=key(d), matches=items.filter(e=>occurs(e,day));visibleCount+=matches.length;
        cells+=`<div class="event-day ${d.getMonth()!==date.getMonth()?'event-other-month':''} ${day===dayKey(new Date())?'event-today':''}"><time datetime="${day}">${d.getDate()}</time>${matches.map(chip).join('')}</div>`;
      }
      body.innerHTML=`<div class="event-grid-scroll"><div class="event-month-grid ${state.view==='week'?'event-week-grid':''}" role="group" aria-label="${esc(title)} calendar">${cells}</div></div>${visibleCount?'':'<p class="empty">No matching events in this period. Use the month selector or Year list to explore the programme.</p>'}`;
    }
  }
  function detail(slug) {
    const e=state.events.find(item=>item.slug===slug);if(!e)return;
    document.getElementById('eventDirectoryDialog')?.remove();
    const dialog=document.createElement('dialog');dialog.id='eventDirectoryDialog';
    const fields={'Dates':`${dateText(e.starts_at)} – ${dateText(e.ends_at||e.starts_at)}${e.all_day?' · All day':` · ${timeText(e.starts_at)} SAST`}`,
      'Event type':e.event_type,'Venue':e.venue,'City / area':e.city_area,'Full address':e.full_address,
      'Status / confirmation':e.date_venue_status,'Priority':e.priority,'Sectors / focus':e.relevant_sectors,
      'Recommended stage':e.recommended_stage,'Participation':e.recommended_participation,
      'Organiser / owner':e.organiser,'Contact':e.contact_person,'Email / contact route':e.contact_email,
      'Phone':e.phone,'Registration / deadline':e.registration_deadline,'Purpose':e.description,'Notes / cautions':e.selection_notes};
    const urls=[...(e.official_urls||'').split('|'),e.registration_url,e.meeting_url].map(safeUrl).filter(Boolean);
    dialog.innerHTML=`<div class="modal-head"><div><span class="badge">${esc(labels[e.kind]||'Event')}</span><h2>${esc(e.title)}</h2></div><button type="button" data-event-close aria-label="Close event details">✕</button></div><div class="modal-body"><dl class="event-details">${Object.entries(fields).filter(([,v])=>v).map(([label,value])=>`<dt>${esc(label)}</dt><dd>${esc(value)}</dd>`).join('')}</dl><div class="event-controls">${[...new Set(urls)].map((url,i)=>`<a class="btn secondary" href="${esc(url)}" target="_blank" rel="noopener noreferrer">${i===0?'Official website':'Related link '+(i+1)} ↗</a>`).join('')}${window.AcademyAdmin?.canManageEvents?'<button class="btn" data-event-manage>Manage events</button>':''}</div>${e.source_reference?`<p class="muted">Source: ${esc(e.source_reference)}</p>`:''}</div>`;
    dialog.addEventListener('click',event=>{if(event.target.closest('[data-event-close]'))dialog.close();if(event.target.closest('[data-event-manage]')){dialog.close();location.hash='company-events';}});
    document.body.append(dialog);dialog.showModal();
  }
  async function mount(initial) {
    const version = ++mountVersion;
    state.events=initial.map(e=>({...e,slug:e.slug||e.id}));
    function position() { if(!state.date){const today=dayKey(new Date()), next=state.events.find(e=>dayKey(e.ends_at||e.starts_at)>=today);state.date=fromKey(next?dayKey(next.starts_at):today);}paint(); }
    position();
    try {
      let url=window.ACADEMY_API.events, records=[];
      while(url){const response=await fetch(url,{credentials:'same-origin',headers:{Accept:'application/json'}});if(!response.ok)throw new Error('Could not refresh events');const data=await response.json();records.push(...(Array.isArray(data)?data:data.results));url=data.next||null;}
      if(version!==mountVersion || !document.getElementById('eventCalendarWorkspace'))return;
      state.events=records;position();
    } catch(error) {const host=document.getElementById('eventCalendarWorkspace');if(version===mountVersion && host){const p=document.createElement('p');p.className='notice';p.textContent=error.message;host.prepend(p);}}
  }
  document.addEventListener('click',event=>{
    if(!document.getElementById('eventCalendarWorkspace'))return;
    const button=event.target.closest('button');if(!button)return;
    if(button.dataset.eventDetail) return detail(button.dataset.eventDetail);
    if(button.hasAttribute('data-event-add'))return window.AcademyAdmin.open('events');
    if(button.hasAttribute('data-event-import'))return window.AcademyAdmin.openFundingImport('events');
    if(button.dataset.eventView){state.view=button.dataset.eventView;paint();}
    if(button.hasAttribute('data-event-show-all')){state.view='list';state.listYear='all';state.kind='all';state.query='';paint();}
    if(button.dataset.eventKind){state.kind=state.kind===button.dataset.eventKind?'all':button.dataset.eventKind;paint();}
    if(button.hasAttribute('data-event-today')){state.date=fromKey(dayKey(new Date()));if(state.view==='list')state.listYear=String(state.date.getFullYear());paint();}
    if(button.dataset.eventMove){const amount=Number(button.dataset.eventMove);if(state.view==='week')state.date.setDate(state.date.getDate()+7*amount);else if(state.view==='list'){const year=(state.listYear==='all'?state.date.getFullYear():Number(state.listYear))+amount;state.date=new Date(year,0,1,12);state.listYear=String(year);}else state.date=new Date(state.date.getFullYear(),state.date.getMonth()+amount,1,12);paint();}
  });
  document.addEventListener('change',event=>{if(event.target.id==='eventKind'){state.kind=event.target.value;paint();}if(event.target.id==='eventYear'){state.listYear=event.target.value;if(state.listYear!=='all')state.date=new Date(Number(state.listYear),state.date.getMonth(),1,12);paint();}if(event.target.id==='eventJump' && event.target.value){state.date=fromKey(event.target.value+'-01');state.listYear=String(state.date.getFullYear());paint();}});
  document.addEventListener('input',event=>{if(event.target.id==='eventSearch'){const caret=event.target.selectionStart;state.query=event.target.value;paint();const input=document.getElementById('eventSearch');input.focus();input.setSelectionRange(caret,caret);}});
  window.EventDirectory={markup,mount};
})();
