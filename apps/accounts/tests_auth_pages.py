"""Pages de connexion et d'inscription : affichage, erreurs, redirections."""
import re

from django.contrib.auth.models import User
from django.core import mail
from django.core.cache import cache
from django.test import TestCase
from django.urls import reverse

PASSWORD = 'Lune-Argent-984'


class AuthPageTestCase(TestCase):
    def setUp(self):
        cache.clear()  # la limite de 5 envois par minute est partagée entre les tests
        self.user = User.objects.create_user('selene', 'selene@test.invalid', PASSWORD)

    def assertLoggedIn(self):
        self.assertIn('_auth_user_id', self.client.session)

    def assertNotLoggedIn(self):
        self.assertNotIn('_auth_user_id', self.client.session)


class LoginPageTests(AuthPageTestCase):
    url = '/accounts/login/'

    def test_initial_display_has_labels_and_no_error(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Bon retour parmi nous")
        self.assertContains(response, '<label for="id_username">Adresse e-mail ou nom d&#x27;utilisateur</label>', html=True)
        self.assertContains(response, '<label for="id_password">Mot de passe</label>', html=True)
        self.assertContains(response, reverse('accounts:password_reset'))
        self.assertContains(response, reverse('accounts:register'))
        self.assertNotContains(response, 'auth-alert-error')
        self.assertNotContains(response, '{{')

    def test_login_with_username_or_email(self):
        for identifier in ('selene', 'SELENE@test.invalid'):
            with self.subTest(identifier=identifier):
                response = self.client.post(self.url, {'username': identifier, 'password': PASSWORD})
                self.assertRedirects(response, reverse('accounts:client_dashboard'))
                self.assertLoggedIn()
                self.client.logout()

    def test_wrong_password_error_is_shown_once_in_the_page(self):
        response = self.client.post(self.url, {'username': 'selene', 'password': 'faux'})
        self.assertContains(response, "Identifiant ou mot de passe incorrect", count=1)
        self.assertContains(response, 'role="alert"', count=1)
        self.assertContains(response, 'value="selene"')
        self.assertNotLoggedIn()

    def test_empty_submission_points_to_each_field(self):
        response = self.client.post(self.url, {})
        self.assertContains(response, 'id="id_username_error"')
        self.assertContains(response, 'id="id_password_error"')
        self.assertContains(response, "Veuillez saisir votre mot de passe.")
        self.assertNotContains(response, "Identifiant ou mot de passe incorrect")

    def test_internal_next_is_followed(self):
        response = self.client.post(f'{self.url}?next=/formations/mon-espace/', {'username': 'selene', 'password': PASSWORD})
        self.assertRedirects(response, '/formations/mon-espace/', fetch_redirect_response=False)

    def test_external_next_is_ignored(self):
        for target in ('https://evil.example/', '//evil.example/', 'javascript:alert(1)', 'https:evil.example'):
            with self.subTest(target=target):
                cache.clear()
                response = self.client.post(f'{self.url}?next={target}', {'username': 'selene', 'password': PASSWORD})
                self.assertRedirects(response, reverse('accounts:client_dashboard'), fetch_redirect_response=False)
                self.client.logout()

    def test_logout_message_is_displayed(self):
        self.client.force_login(self.user)
        response = self.client.post(reverse('accounts:logout'), follow=True)
        self.assertContains(response, "Vous avez été déconnecté.")


class RegisterPageTests(AuthPageTestCase):
    url = '/accounts/register/'

    def data(self, **changes):
        return {
            'first_name': 'Ama', 'last_name': 'Kossi', 'username': 'ama', 'email': 'ama@test.invalid',
            'phone': '90010203', 'address': '', 'city': '', 'password1': PASSWORD, 'password2': PASSWORD, **changes,
        }

    def test_every_form_field_is_displayed_with_its_label(self):
        response = self.client.get(self.url)
        self.assertContains(response, "Créez votre compte")
        self.assertNotContains(response, '{{')
        self.assertNotContains(response, 'auth-alert-error')
        self.assertNotContains(response, 'has-error')
        for field in response.context['form']:
            with self.subTest(field=field.name):
                self.assertContains(response, f'for="{field.id_for_label}"', count=1)
                self.assertContains(response, f'name="{field.html_name}"', count=1)
        self.assertContains(response, 'id="id_username_helptext"')

    def test_valid_registration_creates_account_then_login_works(self):
        response = self.client.post(self.url, self.data(city='Lomé'))
        self.assertRedirects(response, reverse('accounts:client_dashboard'))
        user = User.objects.get(username='ama')
        self.assertEqual((user.first_name, user.email), ('Ama', 'ama@test.invalid'))
        self.assertEqual((user.profile.phone, user.profile.city), ('22890010203', 'Lomé'))
        self.client.logout()
        self.client.post('/accounts/login/', {'username': 'ama@test.invalid', 'password': PASSWORD})
        self.assertLoggedIn()

    def test_invalid_data_is_explained_next_to_the_field(self):
        cases = {
            'email_pris': ({'email': 'selene@test.invalid'}, 'email', "déjà utilisée"),
            'identifiant_pris': ({'username': 'selene'}, 'username', "existe déjà"),
            'mot_de_passe_faible': ({'password1': '123', 'password2': '123'}, 'password2', "trop court"),
            'confirmation': ({'password2': 'autre'}, 'password2', "ne correspondent pas"),
            'telephone': ({'phone': '123'}, 'phone', "8 chiffres"),
        }
        for name, (changes, field, message) in cases.items():
            with self.subTest(name):
                cache.clear()
                response = self.client.post(self.url, self.data(**changes))
                self.assertContains(response, f'id="id_{field}_error"', count=1)
                self.assertContains(response, message)
                self.assertContains(response, "Certains champs sont à corriger")
                self.assertFalse(User.objects.filter(username='ama').exists())

    def test_empty_submission_reports_all_required_fields_only(self):
        response = self.client.post(self.url, {})
        for name in ('first_name', 'last_name', 'username', 'email', 'phone', 'password1', 'password2'):
            self.assertContains(response, f'id="id_{name}_error"')
        for name in ('address', 'city'):
            self.assertNotContains(response, f'id="id_{name}_error"')
        self.assertNotContains(response, "Ce champ est obligatoire")


class ForgottenPasswordTests(AuthPageTestCase):
    url = '/accounts/mot-de-passe/oublie/'

    def test_full_journey(self):
        self.assertEqual(self.client.get(self.url).status_code, 200)
        response = self.client.post(self.url, {'email': 'selene@test.invalid'})
        self.assertRedirects(response, reverse('accounts:password_reset_done'))
        self.assertEqual(len(mail.outbox), 1)
        path = re.search(r'/accounts/mot-de-passe/reinitialiser/[^/\s]+/[^/\s]+/', mail.outbox[0].body).group(0)
        response = self.client.get(path, follow=True)
        new_password = 'Etoile-Cuivre-517'
        response = self.client.post(
            response.redirect_chain[-1][0], {'new_password1': new_password, 'new_password2': new_password})
        self.assertRedirects(response, reverse('accounts:password_reset_complete'))
        self.client.post('/accounts/login/', {'username': 'selene', 'password': new_password})
        self.assertLoggedIn()

    def test_rate_limit_still_applies(self):
        for _ in range(5):
            self.client.post(self.url, {'email': 'inconnu@test.invalid'})
        response = self.client.post(self.url, {'email': 'selene@test.invalid'}, follow=True)
        self.assertContains(response, "Trop de tentatives de réinitialisation")
        self.assertEqual(mail.outbox, [])
