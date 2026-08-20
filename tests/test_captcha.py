import unittest

from edus_monitor.captcha import CaptchaObservation, detect_captcha


class _Locator:
    def __init__(self, counts, visible=True):
        self._counts = counts
        self._visible = visible

    def count(self):
        return self._counts

    def is_visible(self):
        return self._visible


class _Page:
    def __init__(self, selectors=(), texts=(), hidden_selectors=(), hidden_texts=()):
        self._selectors = set(selectors)
        self._texts = set(texts)
        self._hidden_selectors = set(hidden_selectors)
        self._hidden_texts = set(hidden_texts)

    def locator(self, selector):
        return _Locator(
            1 if selector in self._selectors or selector in self._hidden_selectors else 0,
            selector not in self._hidden_selectors,
        )

    def get_by_text(self, text):
        matching_texts = {value for value in self._texts if text.casefold() in value.casefold()}
        matching_hidden = {
            value for value in self._hidden_texts if text.casefold() in value.casefold()
        }
        return _Locator(
            1 if matching_texts or matching_hidden else 0,
            not matching_hidden,
        )


class CaptchaDetectorTests(unittest.TestCase):
    def test_visible_captcha_marker_is_reported_without_challenge_content(self):
        observation = detect_captcha(_Page(selectors=("[id*='captcha' i]",)))

        self.assertEqual(observation, CaptchaObservation(present=True, kind="image"))
        self.assertFalse(hasattr(observation, "challenge_text"))

    def test_normal_login_page_has_no_captcha_observation(self):
        self.assertEqual(detect_captcha(_Page()), CaptchaObservation(present=False))

    def test_text_marker_is_coarse_and_contains_no_challenge_text(self):
        observation = detect_captcha(_Page(texts=("CAPTCHA",)))

        self.assertEqual(observation, CaptchaObservation(present=True, kind="text"))

    def test_hidden_captcha_marker_is_ignored(self):
        observation = detect_captcha(
            _Page(hidden_selectors=("[id*='captcha' i]",), hidden_texts=("captcha",))
        )

        self.assertEqual(observation, CaptchaObservation(present=False))


if __name__ == "__main__":
    unittest.main()
