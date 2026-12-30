import os
from pathlib import Path
from dotenv import load_dotenv

BASE_DIR = Path(__file__).resolve().parent.parent
if "PYTEST_CURRENT_TEST" not in os.environ and os.getenv("AIA_OFFLINE_DETERMINISTIC") != "1":
    load_dotenv(BASE_DIR / ".env")

INVOICE_DIR = BASE_DIR / "data" / "incoming"
ERP_DATA_DIR = BASE_DIR / "data" / "ERP_mockdata"
REPORTS_DIR = BASE_DIR / "reports"
VECTORSTORE_DIR = BASE_DIR / "vectorstore"
RULES_PATH = BASE_DIR / "configs" / "rules.yaml"

MOCK_ERP_URL = os.getenv("MOCK_ERP_URL", "http://127.0.0.1:8000").rstrip("/")
LITELLM_MODEL = os.getenv("LITELLM_MODEL", "bedrock/cohere.command-r-plus-v1:0")
LITELLM_EMBED_MODEL = os.getenv("LITELLM_EMBED_MODEL", "bedrock/cohere.embed-english-v3")
AWS_REGION = os.getenv("AWS_REGION", "us-east-1")
