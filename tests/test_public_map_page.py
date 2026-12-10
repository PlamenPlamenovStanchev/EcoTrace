from django.urls import reverse


def test_public_map_page_is_anonymous_and_has_a_server_rendered_fallback(client):
    response = client.get(reverse('core:public-map'))

    assert response.status_code == 200
    assert 'data-react-island="public-observation-map"' in response.content.decode()
    assert 'Interactive mapping is unavailable right now.' in response.content.decode()
    assert reverse('observations:public-list') in response.content.decode()


def test_navigation_links_to_the_public_map(client):
    response = client.get(reverse('core:home'))

    assert response.status_code == 200
    assert reverse('core:public-map') in response.content.decode()
