"""Churchill–Lewis descriptive framework, without an invented numerical classifier."""
SOURCE = 'Churchill & Lewis (1983), The Five Stages of Small-Business Growth, Harvard Business Review 61(3).'
SOURCE_URL = 'https://hbr.org/1983/05/the-five-stages-of-small-business-growth'
STAGE_DESCRIPTIONS = {
 'existence':('Existence','Finding customers and delivering the offering; the owner directly runs a simple organization.'),
 'survival':('Survival','A workable business seeks enough cash to continue and cover its economic needs.'),
 'success_disengagement':('Success — disengagement','A profitable, stable business supports increasing owner separation and functional management.'),
 'success_growth':('Success — growth','The owner commits resources to expansion, developing managers and systems to support it.'),
 'take_off':('Take-off','Rapid expansion puts delegation and growth financing at the centre of management concerns.'),
 'resource_maturity':('Resource maturity','Experienced decentralized management and developed systems consolidate gains while preserving entrepreneurial flexibility.'),
}
FACTORS = {'management_style':'Management style','organization':'Organizational structure','formal_systems':'Formal systems',
 'strategic_goals':'Strategic goals','owner_involvement':'Owner involvement','customer_position':'Customers and delivery','cash_position':'Cash and financing'}
# Legacy compatibility only. Old scores never classify maturity.
INDICATORS = ['customer_validation','delivery_reliability','financial_controls','delegation','documented_processes','strategic_planning','growth_financing','management_depth','innovation_process']
STAGES = ['Existence','Survival','Success','Take-off','Resource maturity']


def assess(periods=None, indicators=None, profile=None):
    profile = profile or {}
    proposed = profile.get('proposed_stage','')
    missing = [label for key,label in FACTORS.items() if not profile.get(key,'').strip()]
    return {'stage':'Insufficient evidence' if not any(profile.get(key) for key in FACTORS) else 'Qualitative review — no automatic stage assigned',
        'stage_number':None,'proposed_stage':proposed,'proposed_stage_label':STAGE_DESCRIPTIONS.get(proposed,('Not selected',''))[0],
        'profile':profile,'missing_details':missing,'method':'Churchill–Lewis (1983): qualitative comparison',
        'source':SOURCE,'source_url':SOURCE_URL,'model_version':'churchill-lewis-1983',
        'stages':[{'code':key,'stage':value[0],'description':value[1]} for key,value in STAGE_DESCRIPTIONS.items()],
        'next_actions':['Describe '+label.lower() for label in missing],
        'limitations':'The proposed stage is the owner’s hypothesis. AI discussion of its fit is an interpretation, not a published scoring rule. No numerical maturity score, threshold or certainty percentage is calculated. Legacy 0–4 scores are not used.'}
