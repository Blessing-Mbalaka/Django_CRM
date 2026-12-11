from django.core.management.base import BaseCommand
from apps.academy.models import AcademyResource, AcademyResourceCategory


class Command(BaseCommand):
    help = 'Add reviewed external PDF learning resources without overwriting existing content.'

    def handle(self, **options):
        category, _ = AcademyResourceCategory.objects.get_or_create(slug='business-planning-pdfs', defaults={'name': 'Business planning PDFs'})
        rows = [
            ('score-startup-planning', 'SCORE: business idea and planning worksheets', 'A startup planning guide with business idea, market and financial planning exercises. Source: SCORE. Some examples use the US context.', 'https://score-media-prod.us-ord-1.linodeobjects.com/wp-content/uploads/2011/10/05063612/Business-Plan-Template.pdf'),
            ('ilo-recycling-business', 'ILO: start a recycling business', 'Practical worksheets for market research, costing, startup capital, cash flow and an action plan. Source: International Labour Organization; examples focus on community recycling enterprises.', 'https://www.ilo.org/sites/default/files/wcmsp5/groups/public/@ed_emp/@emp_policy/@invest/documents/instructionalmaterial/wcms_114978.pdf'),
        ]
        for slug, title, description, url in rows:
            _, created = AcademyResource.objects.get_or_create(slug=slug, defaults={'category':category, 'title':title, 'description':description, 'external_url':url, 'is_published':True})
            self.stdout.write(('Added: ' if created else 'Kept: ') + title)
