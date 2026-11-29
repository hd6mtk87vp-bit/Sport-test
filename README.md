# health-sync

Collecte quotidienne et automatique de donnees de sante (Garmin Connect, Withings,
Apple Watch via export iPhone) vers des CSV simples, lisibles par n'importe quelle IA.

## Principes

- **Le code vit ici, hors du dossier de donnees.** Les donnees vivent dans le dossier
  synchronise indique par `data_dir` dans `config.yaml`. Les deux ne se melangent pas.
- **Secrets uniquement dans le trousseau du systeme** (Keychain / Credential Manager /
  Secret Service via `keyring`). Jamais dans un fichier, jamais dans le dossier de donnees.
- **Un seul passage reussi par jour**, planifie par le natif (launchd / systemd user timer
  `Persistent=true` / Planificateur de taches DAILY + ONLOGON). Si la machine dormait,
  le passage part au reveil / a l'ouverture de session.
- Champ vide = donnee inexistante a la source (jamais 0). Heures en heure locale.

## Installation

```bash
pip install -r requirements.txt          # base seule (suffisant pour Apple Watch)
# pip install -r requirements-garmin.txt  # extra optionnel, seulement si tu ajoutes Garmin
cp config.example.yaml config.yaml   # renseigne data_dir, l'heure, les sources
python -m health_sync init            # cree le dossier de donnees + README.md/AGENTS.md
python -m health_sync setup garmin    # connexion interactive (MFA comprise), une fois
python -m health_sync setup withings  # cree l'app developpeur gratuite, OAuth en local
python -m health_sync install-scheduler
python -m health_sync daily --force  # premier passage manuel
python -m health_sync status          # etat lu en premier par une IA (status.json)
```

## Commandes

| Commande | Effet |
|---|---|
| `daily [--force]` | passage du jour : 3 derniers jours d'activite + pesees depuis derniere mesure - 7 j |
| `backfill --source garmin [--from ... --to ...]` | tout l'historique, resumable apres interruption |
| `setup garmin\|withings` | reconnexion interactive (seule fois ou le mot de passe est demande) |
| `install-scheduler` / `uninstall-scheduler` | lancement automatique natif |
| `status` | affiche `status.json` |

## Sources

- **Garmin** : pas d'API officielle particulier -> `garminconnect` (communautaire).
  Jetons en cache dans le trousseau ; si refusés, le passage automatique notifie et
  passe a la source suivante, sans jamais retenter le mot de passe.
- **Withings** : API officielle OAuth2, app developpeur gratuite, retour sur
  `http://localhost:8765/callback` (boucle locale uniquement).
- **Apple Watch** : pas d'API depuis un ordinateur. L'app iPhone
  [Health Auto Export - JSON+CSV](https://apps.apple.com/us/app/health-auto-export-json-csv/id1115567069)
  exporte automatiquement Apple Sante (CSV/JSON) vers **iCloud Drive -> Auto Export/<nom de l'automatisation>**
  (chemin fixe de l'app) ; le script lit ces exports via `apple_raw_dir` dans `config.yaml`.
- **Import manuel** : deposer l'export du fabricant dans `manual_import/`.

## Tests

```bash
python -m pytest tests/ -q
```
