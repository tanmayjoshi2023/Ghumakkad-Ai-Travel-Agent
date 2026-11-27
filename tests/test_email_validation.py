import unittest

from agents.email_validation import is_valid_email_address


class EmailValidationTests(unittest.TestCase):
    def test_accepts_common_email_addresses_and_surrounding_whitespace(self):
        self.assertTrue(is_valid_email_address('person+travel@example.com'))
        self.assertTrue(is_valid_email_address(' person@example.co '))

    def test_rejects_malformed_or_undeliverable_addresses(self):
        for address in (
            '',
            'person',
            'person@localhost',
            'person@invalid',
            'person..name@example.com',
            '.person@example.com',
            'person@-example.com',
            'person@example-.com',
            'person@example.com extra',
            'person@@example.com',
        ):
            with self.subTest(address=address):
                self.assertFalse(is_valid_email_address(address))


if __name__ == '__main__':
    unittest.main()
