import unittest

import keyring

from gsheet_desktop.token_store import KeyringTokenStore, MemoryTokenStore, StoredLogin


# 실제 자격 증명과 섞이지 않게 딕셔너리로 저장소를 대신한다.
class FakeKeyring:
    def __init__(self): self.data = {}
    def get_password(self, service, user): return self.data.get((service, user))
    def set_password(self, service, user, value): self.data[(service, user)] = value
    def delete_password(self, service, user):
        if (service, user) not in self.data: raise keyring.errors.PasswordDeleteError()
        del self.data[(service, user)]

LOGIN = StoredLogin("rt", "hong@example.kr")

class StoreContract:                  # 두 저장소가 같은 약속을 지키는지
    def test_empty(self): self.assertIsNone(self.store.load())
    def test_save_then_load(self):
        self.store.save(LOGIN); self.assertEqual(self.store.load(), LOGIN)
    def test_clear(self):
        self.store.save(LOGIN); self.store.clear(); self.assertIsNone(self.store.load())
    def test_clear_when_empty(self): self.store.clear()

class MemoryTokenStoreTest(StoreContract, unittest.TestCase):
    def setUp(self): self.store = MemoryTokenStore()

class KeyringTokenStoreTest(StoreContract, unittest.TestCase):
    def setUp(self): self.backend = FakeKeyring(); self.store = KeyringTokenStore(self.backend)
    def test_uses_fixed_names(self):
        self.store.save(LOGIN)
        self.assertEqual(list(self.backend.data), [("gsheet-desktop", "login")])
    def test_corrupt_value_is_treated_as_empty(self):
        for bad in ("{ 깨진", '{"refresh_token": "rt"}', '"문자열"'):
            self.backend.data[("gsheet-desktop", "login")] = bad
            self.assertIsNone(self.store.load())
