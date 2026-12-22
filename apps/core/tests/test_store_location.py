"""Section « Notre Localisation » de l'accueil : carte Google Maps et bouton d'itinéraire."""
from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, TestCase, override_settings

from apps.core.middleware import SecurityHeadersMiddleware

# Fiche officielle : https://maps.app.goo.gl/F4pkQqMYJJ4mxwg89
PLACE_FEATURE_ID = '0x102157ac0d43f93f%3A0x5dcccde43bdf92e8'
PLACE_ID = 'ChIJP_lDDaxXIRAR6JLfO-TNzF0'


def _csp_directives():
    middleware = SecurityHeadersMiddleware(lambda request: HttpResponse('ok'))
    response = middleware(RequestFactory().get('/'))
    header = response.headers['Content-Security-Policy']
    return {part.split()[0]: part.split()[1:] for part in header.split('; ')}


@override_settings(DEBUG=False)
class StoreLocationCspTests(SimpleTestCase):
    def test_frame_src_allows_only_google_maps_embed(self):
        frame_src = _csp_directives()['frame-src']
        self.assertIn('https://www.google.com/maps/embed', frame_src)
        # Pas d'ouverture générale à Google ni de joker.
        self.assertNotIn('https://www.google.com', frame_src)
        self.assertNotIn('*', frame_src)
        self.assertNotIn('https:', frame_src)

    def test_other_directives_are_unchanged(self):
        directives = _csp_directives()
        self.assertEqual(directives['default-src'], ["'self'"])
        self.assertEqual(directives['frame-ancestors'], ["'none'"])
        self.assertEqual(
            directives['script-src'],
            ["'self'", "'unsafe-inline'", 'https://cdn.jsdelivr.net', 'https://cdnjs.cloudflare.com'],
        )
        for source in ("'self'", 'https://www.youtube.com', 'https://www.youtube-nocookie.com',
                       'https://player.vimeo.com', 'https://*.cloudinary.com'):
            self.assertIn(source, directives['frame-src'])


class HomeStoreLocationTests(TestCase):
    def setUp(self):
        self.html = self.client.get('/').content.decode()

    def test_map_embeds_the_official_place(self):
        self.assertIn('https://www.google.com/maps/embed?pb=', self.html)
        self.assertIn(PLACE_FEATURE_ID, self.html)
        self.assertIn('!2d1.186983!3d6.2092365!', self.html)

    def test_directions_button_targets_the_official_place(self):
        self.assertIn('id="store-directions-link"', self.html)
        self.assertIn(
            'href="https://www.google.com/maps/dir/?api=1&amp;destination=Boutique%20spirituelle%20Venus%20Luna'
            f'&amp;destination_place_id={PLACE_ID}"',
            self.html,
        )
        self.assertNotIn('href="#" class="btn-gold-action', self.html)
