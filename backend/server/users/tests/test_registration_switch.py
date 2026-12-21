"""Registration switches: public config and the social signup adapter agree."""

import json
from types import SimpleNamespace

from django.test import RequestFactory, override_settings
from rest_framework.test import APITestCase

from users.adapters import CustomSocialAccountAdapter


class RegistrationConfigTests(APITestCase):
    def _config(self):
        response = self.client.get('/api/auth/config/')
        self.assertEqual(response.status_code, 200, response.content)
        return response.json()['registration']

    @override_settings(DISABLE_REGISTRATION=False, SOCIALACCOUNT_ALLOW_SIGNUP=False)
    def test_open_registration_without_social_signup(self):
        registration = self._config()
        self.assertTrue(registration['enabled'])
        self.assertFalse(registration['social_enabled'])

    @override_settings(DISABLE_REGISTRATION=False, SOCIALACCOUNT_ALLOW_SIGNUP=True)
    def test_open_registration_with_social_signup(self):
        registration = self._config()
        self.assertTrue(registration['enabled'])
        self.assertTrue(registration['social_enabled'])

    @override_settings(DISABLE_REGISTRATION=True, SOCIALACCOUNT_ALLOW_SIGNUP=True)
    def test_closed_registration_hides_social_signup(self):
        registration = self._config()
        self.assertFalse(registration['enabled'])
        self.assertFalse(registration['social_enabled'])

    @override_settings(DISABLE_REGISTRATION=True, SOCIALACCOUNT_ALLOW_SIGNUP=False)
    def test_closed_registration_and_social_signup(self):
        registration = self._config()
        self.assertFalse(registration['enabled'])
        self.assertFalse(registration['social_enabled'])


class SocialSignupAdapterTests(APITestCase):
    def _login(self, is_existing):
        return SimpleNamespace(is_existing=is_existing)

    def _request(self, body=None):
        request = RequestFactory().post(
            '/api/auth/browser/v1/auth/social/',
            data=json.dumps(body or {}),
            content_type='application/json',
        )
        request.session = self.client.session
        return request

    def _open(self, request, is_existing):
        adapter = CustomSocialAccountAdapter()
        return adapter.is_open_for_signup(request, self._login(is_existing))

    @override_settings(DISABLE_REGISTRATION=True, SOCIALACCOUNT_ALLOW_SIGNUP=True)
    def test_disabled_registration_blocks_new_social_signup(self):
        self.assertFalse(self._open(self._request(), is_existing=False))

    @override_settings(DISABLE_REGISTRATION=True, SOCIALACCOUNT_ALLOW_SIGNUP=True)
    def test_disabled_registration_keeps_existing_social_login(self):
        self.assertTrue(self._open(self._request(), is_existing=True))

    @override_settings(DISABLE_REGISTRATION=False, SOCIALACCOUNT_ALLOW_SIGNUP=True)
    def test_open_registration_allows_new_social_signup(self):
        self.assertTrue(self._open(self._request(), is_existing=False))

    @override_settings(DISABLE_REGISTRATION=False, SOCIALACCOUNT_ALLOW_SIGNUP=False)
    def test_social_switch_blocks_only_new_social_signup(self):
        self.assertFalse(self._open(self._request(), is_existing=False))
        self.assertTrue(self._open(self._request(), is_existing=True))

    @override_settings(DISABLE_REGISTRATION=True, SOCIALACCOUNT_ALLOW_SIGNUP=True)
    def test_valid_invite_allows_new_social_signup_when_registration_closed(self):
        from invitations.utils import get_invitation_model

        invitation = get_invitation_model().create('social-invited@example.com')
        invitation.sent = invitation.created
        invitation.save()

        request = self._request({'invite_key': invitation.key})

        self.assertTrue(self._open(request, is_existing=False))

    @override_settings(DISABLE_REGISTRATION=True, SOCIALACCOUNT_ALLOW_SIGNUP=True)
    def test_invalid_invite_does_not_bypass_registration_switch(self):
        request = self._request({'invite_key': 'not-a-real-key'})

        self.assertFalse(self._open(request, is_existing=False))
