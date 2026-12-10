from django.views.generic import TemplateView


class HomeView(TemplateView):
    template_name = 'core/home.html'


class AboutView(TemplateView):
    template_name = 'core/about.html'


class PublicMapView(TemplateView):
    template_name = 'core/public_map.html'


class PublicStatisticsView(TemplateView):
    template_name = 'core/public_statistics.html'
