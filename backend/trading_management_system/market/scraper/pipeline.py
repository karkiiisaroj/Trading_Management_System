from dataclasses import dataclass, field

from django.db import transaction
from django.utils import timezone

from market.models import ImportRun, MarketData, Security

from .rows import RowError, parse_row
from .sources import SourceError

MAX_BAD_ROW_SHARE = 0.5  # abort the run when more than half the rows are bad


@dataclass
class Report:
    inserted: int = 0
    updated: int = 0
    unchanged: int = 0
    skipped: int = 0
    errors: list = field(default_factory=list)
    status: str = ImportRun.Status.SUCCESS


def run_import(source, *, today=None):
    """Fetch, validate and upsert. Returns a Report and records an ImportRun."""
    run = ImportRun.objects.create(source=f"{source.name}")
    report = Report()
    try:
        raw_rows = source.fetch()
    except SourceError as error:
        return _finish(run, report, ImportRun.Status.FAILED, str(error))
    except Exception as error:  # a broken source must never crash the caller
        return _finish(run, report, ImportRun.Status.FAILED, f"Unexpected source error: {error}")

    if not raw_rows:
        return _finish(run, report, ImportRun.Status.FAILED, "The source returned no rows.")

    securities = {s.symbol: s for s in Security.objects.filter(is_active=True, company__is_active=True)}
    good = {}
    for number, raw in enumerate(raw_rows, start=2):  # row 1 is the header
        try:
            row = parse_row(raw, today=today)
            if row.symbol not in securities:
                raise RowError(f"unknown or inactive symbol {row.symbol}")
        except RowError as error:
            report.skipped += 1
            report.errors.append(f"row {number}: {error}")
            continue
        good[(row.symbol, row.trading_date)] = row  # a repeated row: the last one wins

    if report.skipped / len(raw_rows) > MAX_BAD_ROW_SHARE:
        return _finish(
            run, report, ImportRun.Status.FAILED,
            f"Aborted: {report.skipped} of {len(raw_rows)} rows were invalid. Nothing was saved.",
        )

    with transaction.atomic():
        for (symbol, trading_date), row in good.items():
            values = {
                "open_price": row.open_price, "high_price": row.high_price,
                "low_price": row.low_price, "close_price": row.close_price,
                "volume": row.volume, "turnover": row.turnover,
            }
            existing = MarketData.objects.filter(security=securities[symbol], trading_date=trading_date).first()
            if existing is None:
                MarketData.objects.create(security=securities[symbol], trading_date=trading_date, **values)
                report.inserted += 1
            elif any(getattr(existing, k) != v for k, v in values.items()):
                for k, v in values.items():
                    setattr(existing, k, v)
                existing.save()
                report.updated += 1
            else:
                report.unchanged += 1

    status = ImportRun.Status.PARTIAL if report.skipped else ImportRun.Status.SUCCESS
    return _finish(run, report, status, "")


def _finish(run, report, status, message):
    report.status = status
    if message:
        report.errors.insert(0, message)
    run.status = status
    run.inserted, run.updated = report.inserted, report.updated
    run.unchanged, run.skipped = report.unchanged, report.skipped
    run.message = "\n".join(report.errors)[:4000]
    run.finished_at = timezone.now()
    run.save()
    return report
