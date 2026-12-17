"""Cloud Run entry point: `uvicorn worker.main:app`."""

from worker.app import production_app

app = production_app()
