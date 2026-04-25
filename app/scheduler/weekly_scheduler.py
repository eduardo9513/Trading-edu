try:
    from apscheduler.schedulers.background import BackgroundScheduler
    from apscheduler.triggers.cron import CronTrigger
except Exception:  # pragma: no cover - optional dependency
    BackgroundScheduler = None
    CronTrigger = None

from app.evaluation.weekly_review import run_weekly_review


def start_weekly_scheduler():
    if BackgroundScheduler is None or CronTrigger is None:
        print("[!] apscheduler no está instalado. La auditoría semanal no se programará.")
        return None

    scheduler = BackgroundScheduler()
    scheduler.add_job(
        run_weekly_review,
        trigger=CronTrigger(day_of_week="sun", hour=18, minute=0),
        id="weekly_review_job",
        replace_existing=True,
        coalesce=True,
        max_instances=1,
    )
    scheduler.start()
    print("⏰ Programador de auditoría semanal iniciado (domingos 18:00).")
    return scheduler
