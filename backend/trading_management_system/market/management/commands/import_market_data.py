from django.core.management.base import BaseCommand, CommandError

from market.scraper.pipeline import run_import
from market.scraper.sources import CsvFileSource, CsvUrlSource, HtmlTableSource


class Command(BaseCommand):
    help = "Import daily market data from a CSV file, a CSV URL or an HTML table page."

    def add_arguments(self, parser):
        group = parser.add_mutually_exclusive_group(required=True)
        group.add_argument("--csv", help="Path to a CSV file")
        group.add_argument("--csv-url", help="URL of a CSV file")
        group.add_argument("--html-url", help="URL of a page with a price table")

    def handle(self, *args, **options):
        if options["csv"]:
            source = CsvFileSource(options["csv"])
        elif options["csv_url"]:
            source = CsvUrlSource(options["csv_url"])
        else:
            source = HtmlTableSource(options["html_url"])

        report = run_import(source)
        self.stdout.write(
            f"{report.status}: {report.inserted} added, {report.updated} updated, "
            f"{report.unchanged} unchanged, {report.skipped} skipped."
        )
        for line in report.errors[:20]:
            self.stdout.write(f"  - {line}")
        if report.status == "FAILED":
            raise CommandError("Import failed. Nothing was saved.")
