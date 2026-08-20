import unittest

from edus_monitor.captcha import CaptchaObservation, detect_captcha


class _Locator:
    def __init__(self, counts):
        self._counts = counts

    def count(self):
        return self._counts


class _Page:
    def __init__(self, selectors=(), texts=()):
        self._selectors = set(selectors)
        self._texts = set(texts)

    def locator(self, selector):
        return _Locator(1 if selector in self._selectors else 0)

    def get_by_text(self, text):
        return _Locator(1 if text in self._texts else 0)


class CaptchaDetectorTests(unittest.TestCase):
    def test_visible_captcha_marker_is_reported_without_challenge_content(self):
        observation = detect_captcha(_Page(selectors=("[id*='captcha' i]",)))

        self.assertEqual(observation, CaptchaObservation(present=True, kind="image"))
        self.assertFalse(hasattr(observation, "challenge_text"))

    def test_normal_login_page_has_no_captcha_observation(self):
        self.assertEqual(detect_captcha(_Page()), CaptchaObservation(present=False))

    def test_text_marker_is_coarse_and_contains_no_challenge_text(self):
        observation = detect_captcha(_Page(texts=("captcha",)))

        self.assertEqual(observation, CaptchaObservation(present=True, kind="text"))


if __name__ == "__main__":
    unittest.main()
