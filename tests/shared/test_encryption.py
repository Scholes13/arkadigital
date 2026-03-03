from shared.encryption import encrypt_credentials, decrypt_credentials


def test_encrypt_decrypt_roundtrip():
    key = "test-key-32-chars-long-enough!!"
    original = "my-secret-api-key-12345"
    encrypted = encrypt_credentials(original, key)
    assert encrypted != original
    decrypted = decrypt_credentials(encrypted, key)
    assert decrypted == original
