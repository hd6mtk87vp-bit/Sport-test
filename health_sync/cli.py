from __future__ import annotations

import argparse
import json
import sys
from datetime import date, datetime

from .config import load_config
from .datadocs import write_data_docs


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="health_sync",
                                     description="Collecte quotidienne de donnees de sante vers des CSV")
    parser.add_argument("--config", default=None, help="chemin du config.yaml (ou env HEALTH_SYNC_CONFIG)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_daily = sub.add_parser("daily", help="passage quotidien (fenetre 3 jours + pesees -7 jours)")
    p_daily.add_argument("--force", action="store_true", help="rejouer meme si un passage a deja reussi aujourd'hui")

    p_back = sub.add_parser("backfill", help="recupere tout l'historique d'une source, resumable")
    p_back.add_argument("--source", required=True)
    p_back.add_argument("--from", dest="start", default=None, help="YYYY-MM-DD (defaut: checkpoint ou 2015-01-01)")
    p_back.add_argument("--to", dest="end", default=None, help="YYYY-MM-DD (defaut: aujourd'hui)")

    p_setup = sub.add_parser("setup", help="connexion interactive d'une source (MFA comprise)")
    p_setup.add_argument("source", choices=["garmin", "withings"])

    sub.add_parser("install-scheduler", help="installe le lancement automatique natif")
    sub.add_parser("uninstall-scheduler", help="desinstalle le lancement automatique")
    sub.add_parser("status", help="affiche status.json")
    p_init = sub.add_parser("init", help="cree le dossier de donnees + la documentation")
    p_init.add_argument("--force", action="store_true")

    args = parser.parse_args(argv)
    config = load_config(args.config)

    if args.command == "daily":
        from .runner import run_daily
        summary = run_daily(config, force=args.force)
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
        return 0
    if args.command == "backfill":
        from .backfill import run_backfill
        start = date.fromisoformat(args.start) if args.start else None
        end = date.fromisoformat(args.end) if args.end else None
        try:
            summary = run_backfill(config, args.source, start=start, end=end)
        except (KeyboardInterrupt, Exception) as e:
            print(json.dumps({"interrupted": str(e)}, ensure_ascii=False, indent=2))
            print("Relance la meme commande pour reprendre.", file=sys.stderr)
            return 2
        print(json.dumps(summary, ensure_ascii=False, indent=2, default=str))
        return 0
    if args.command == "setup":
        from .sources import make_source
        src = make_source(args.source, config)
        src.setup()
        return 0
    if args.command == "install-scheduler":
        from .scheduler import install_scheduler
        print(json.dumps(install_scheduler(config), ensure_ascii=False, indent=2))
        return 0
    if args.command == "uninstall-scheduler":
        from .scheduler import uninstall_scheduler
        print(json.dumps(uninstall_scheduler(config), ensure_ascii=False, indent=2))
        return 0
    if args.command == "status":
        from .status import Status
        s = Status(config.status_path)
        print(json.dumps(s.data, ensure_ascii=False, indent=2, sort_keys=True))
        return 0
    if args.command == "init":
        written = write_data_docs(config, force=args.force)
        print("Ecrit dans le dossier de donnees:", *written, sep="\n  ")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
