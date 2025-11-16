# encryptor.py
import os
import zipfile
from cryptography.fernet import Fernet
import base64
import hashlib

def derive_key(password: str) -> bytes:
    # Derive 32-byte key for Fernet from password using SHA256
    digest = hashlib.sha256(password.encode()).digest()
    return base64.urlsafe_b64encode(digest)

def zip_folder(folder_path: str, zip_path: str):
    with zipfile.ZipFile(zip_path, 'w', zipfile.ZIP_DEFLATED) as zipf:
        for root, _, files in os.walk(folder_path):
            for file in files:
                abs_path = os.path.join(root, file)
                arcname = os.path.relpath(abs_path, start=folder_path)
                zipf.write(abs_path, arcname)

def encrypt_file(file_path: str, key: bytes):
    with open(file_path, 'rb') as f:
        data = f.read()
    fernet = Fernet(key)
    encrypted = fernet.encrypt(data)
    with open(file_path + '.locked', 'wb') as f:
        f.write(encrypted)
    os.remove(file_path)  # Remove original zip file after encrypting

def decrypt_file(file_path: str, key: bytes):
    with open(file_path, 'rb') as f:
        encrypted = f.read()
    fernet = Fernet(key)
    decrypted = fernet.decrypt(encrypted)
    orig_path = file_path.replace('.locked', '')
    with open(orig_path, 'wb') as f:
        f.write(decrypted)
    os.remove(file_path)
