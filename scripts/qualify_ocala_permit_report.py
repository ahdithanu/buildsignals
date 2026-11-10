"""Offline Ocala PDF qualification; emits only counts and evidence hashes."""

from app.services.ingestion.ocala_reports import main, official_uri, parse_report, qualify_pdf

__all__ = ["official_uri", "parse_report", "qualify_pdf"]

if __name__ == "__main__":
    main()
