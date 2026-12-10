from django.urls import reverse


def test_public_statistics_page_is_anonymous_and_has_a_server_rendered_fallback(client):
    response = client.get(reverse('core:public-statistics'))

    assert response.status_code == 200
    assert 'data-react-island="public-statistics"' in response.content.decode()
    assert 'Interactive statistics are unavailable right now.' in response.content.decode()


def test_navigation_links_to_public_statistics(client):
    response = client.get(reverse('core:home'))

    assert response.status_code == 200
    assert reverse('core:public-statistics') in response.content.decode()


def test_authenticated_dashboard_has_personal_analytics_mount(client, owner):
    client.force_login(owner)

    response = client.get(reverse('accounts:dashboard'))

    assert response.status_code == 200
    assert 'data-react-island="personal-analytics"' in response.content.decode()
    assert 'Personal analytics are unavailable right now.' in response.content.decode()


def test_anonymous_dashboard_access_is_denied(client):
    response = client.get(reverse('accounts:dashboard'))

    assert response.status_code == 302
    assert response.url == f"{reverse('accounts:login')}?next={reverse('accounts:dashboard')}"
