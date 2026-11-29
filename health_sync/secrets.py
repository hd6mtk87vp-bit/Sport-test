"""Stockage des secrets UNIQUEMENT dans le trousseau du systeme.

macOS -> Keychain, Windows -> Credential Manager, Linux -> Secret Service
(via la bibliotheque `keyring`). Aucun secret n'est jamais ecrit dans un
fichier, ni dans le dossier de donnees synchronise.
"""
from __future__ import annotations

import keyring

SERVICE = "health-sync"


def set_secret(account: str, value: str) -> None:
    keyring.set_password(SERVICE, account, value)


def get_secret(account: str) -> str | None:
    return keyring.get_password(SERVICE, account)


def delete_secret(account: str) -> None:
    try:
        keyring.delete_password(SERVICE, account)
    except keyring.errors.PasswordDeleteError:
        pass
