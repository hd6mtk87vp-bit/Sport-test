"""Ecrit la documentation dans le DOSSIER DE DONNEES (pas dans le code) :
README.md (maintenance, une ligne par sujet) et AGENTS.md (pour toute IA).
"""
from __future__ import annotations

from pathlib import Path

README_TEMPLATE = """# Dossier de donnees de sante — maintenance

- Le code vit hors de ce dossier : `{code_dir}` (`python -m health_sync ...` depuis ce dossier).
- Ce dossier contient UNIQUEMENT des donnees + cette doc ; il est destine a etre lu par d'autres outils (IA comprise).
- Relancer a la main : `cd {code_dir} && python -m health_sync daily --force`.
- Voir l'etat : `python -m health_sync status` (ou lire `status.json` en premier).
- Recuperer tout l'historique d'une source : `python -m health_sync backfill --source garmin` (reprend apres interruption).
- Reconnecter Garmin (MFA comprise, une seule fois) : `python -m health_sync setup garmin`.
- Reconnecter Withings (creation app developpeur + OAuth local) : `python -m health_sync setup withings`.
- Reinstaller le lancement automatique : `python -m health_sync install-scheduler`.
- Mots de passe / jetons : uniquement dans le trousseau du systeme (jamais dans un fichier ici).
- Si une API tombe : deposer l'export du fabricant dans `manual_import/`, il sera integre au prochain passage.
- Apple Watch : sur l'iPhone, l'app **Health Auto Export - JSON+CSV** exporte automatiquement Apple Sante en CSV/JSON vers **iCloud Drive -> Auto Export/<nom de l'automatisation>** (chemin impose par l'app ; `apple_raw_dir` dans config.yaml pointe dessus). Deux automations : une "Health Metrics", une "Workouts". Aucun compte, aucun serveur tiers.
- Choix faits : CSV plat (lisible par n'importe quelle IA), une ligne par jour indexee par date, champ vide = donnee inexistante (jamais 0), heures en heure locale, un seul passage reussi par jour.
"""

AGENTS_TEMPLATE = """# AGENTS.md — donnees de sante personnelles et CONFIDENTIELLES

- Ces donnees appartiennent a une personne privee. Elles sont strictement confidentielles : ne jamais les copier, les publier, les envoyer a un service externe, ni les inclure dans un ticket, un log ou une reponse partagee.
- `status.json` : lire EN PREMIER. `last_run_at` / `last_success_at` = date du dernier passage ; `sources.<nom>.status` = ok|error, `rows_updated`, `last_error`. Des donnees avec un status "error" ou un `last_success_at` d'hier sont potentiellement incompletes.
- `<source>_daily.csv` (garmin_daily.csv, withings_daily.csv, apple_health_daily.csv, ...) : une ligne par JOUR, index `date` (YYYY-MM-DD, heure locale). Colonnes : steps, distance_m, active_calories_kcal, total_calories_kcal, resting_hr_bpm, hrv_ms, avg_hr_bpm, max_hr_bpm, sleep_duration_min, deep_sleep_min, light_sleep_min, rem_sleep_min, stress_avg, intensity_minutes, activities_count, activities_duration_min, floors_climbed, hydration_ml. **Un champ vide signifie que la donnee n'existe pas a la source — ne jamais le lire comme 0.**
- `<source>_measurements.csv` : une ligne par MESURE (pesees, etc.), cle `id` = identifiant fourni par le service, `timestamp_local` en heure locale.
- `manual_import/` : depot manuel d'exports fabricant quand une API tombe ; `manual_import/processed/` archive les fichiers deja integres. Les exports bruts de l'app iPhone (Health Auto Export) arrivent dans **iCloud Drive -> Auto Export/** (chemin impose par l'app, lu via `apple_raw_dir`) — ne pas modifier.
- NE JAMAIS modifier : `status.json`, `*_daily.csv`, `*_measurements.csv`, `_state/` — ils sont reecrits a chaque passage.
- Sources : garmin = Garmin Connect (bibliotheque communautaire, jetons en cache), withings = API officielle OAuth2, apple_health = exports de l'app iPhone Health Auto Export.
- Profil de la personne : {profile}
- Objectifs de sante : {goals}
- Comment interpreter :
  - Toujours raisonner sur la MOYENNE A 7 JOURS (moyenne glissante), jamais sur un jour isole — une nuit ou une seance atypique ne dit rien seule.
  - Poids et composition corporelle (balances a impedance) : fiables en TENDANCE (plusieurs semaines), pas en valeur absolue d'un jour (hydratation, heure, alimentation biaisent la valeur ponctuelle).
  - Sommeil : la duree compte, mais la regularite des horaires compte autant.
  - FC au repos et VFC : baissent quand la forme baisse ou qu'une maladie arrive ; une montee de FC repos + baisse de VFC = signal de surmenage.
  - En cas de doute medical, orienter vers un medecin — ces donnees ne remplacent pas un avis medical.
"""


def write_data_docs(config, force: bool = False) -> list[str]:
    config.data_dir.mkdir(parents=True, exist_ok=True)
    written = []
    readme = config.data_dir / "README.md"
    agents = config.data_dir / "AGENTS.md"
    if force or not readme.exists():
        readme.write_text(README_TEMPLATE.format(code_dir=config.code_dir), encoding="utf-8")
        written.append(str(readme))
    if force or not agents.exists():
        agents.write_text(
            AGENTS_TEMPLATE.format(
                profile=config.profile or "(a completer)",
                goals=config.goals or "(a completer)"),
            encoding="utf-8")
        written.append(str(agents))
    return written
