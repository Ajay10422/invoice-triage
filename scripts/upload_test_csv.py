"""
Dev/test helper: upload any supported file to the 'uploads' container
with an x-prompt metadata tag so the pipeline picks it up.

Usage:
    python scripts/upload_test_csv.py --file tests/fixtures/sample_invoices.csv
    python scripts/upload_test_csv.py --file invoice.pdf --prompt "Normalize vendors, flag duplicates"
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

# Load settings from local.settings.json into os.environ (JSON format, not .env)
_settings_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), "local.settings.json")
if os.path.exists(_settings_path):
    with open(_settings_path) as f:
        _data = json.load(f)
    for k, v in _data.get("Values", {}).items():
        os.environ.setdefault(k, str(v))

from azure.storage.blob import BlobServiceClient, ContentSettings

# Map common extensions to MIME types for correct content-type on upload
_CONTENT_TYPES = {
    ".csv":  "text/csv",
    ".tsv":  "text/tab-separated-values",
    ".txt":  "text/plain",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".xls":  "application/vnd.ms-excel",
    ".json": "application/json",
    ".pdf":  "application/pdf",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".jpg":  "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png":  "image/png",
    ".tiff": "image/tiff",
    ".tif":  "image/tiff",
}


def main():
    parser = argparse.ArgumentParser(description="Upload a file to the pipeline's uploads container.")
    parser.add_argument("--file", required=True, help="Path to the file to upload")
    parser.add_argument(
        "--prompt",
        default="Extract, clean, and validate this invoice data.",
        help="Natural language ETL prompt sent to the pipeline",
    )
    parser.add_argument("--container", default="uploads", help="Target blob container (default: uploads)")
    args = parser.parse_args()

    conn_str = os.environ.get("STORAGE_CONNECTION_STRING", "")
    if not conn_str:
        print("ERROR: STORAGE_CONNECTION_STRING not set in environment or local.settings.json")
        sys.exit(1)

    if not os.path.exists(args.file):
        print(f"ERROR: File not found: {args.file}")
        sys.exit(1)

    _, ext = os.path.splitext(args.file.lower())
    content_type = _CONTENT_TYPES.get(ext, "application/octet-stream")
    blob_name = os.path.basename(args.file)

    svc = BlobServiceClient.from_connection_string(conn_str)
    blob_client = svc.get_blob_client(container=args.container, blob=blob_name)

    with open(args.file, "rb") as f:
        data = f.read()

    blob_client.upload_blob(
        data,
        overwrite=True,
        metadata={"x-prompt": args.prompt},
        content_settings=ContentSettings(content_type=content_type),
    )

    print(f"Uploaded: {blob_name} ({len(data):,} bytes, {content_type})")
    print(f"Container: {args.container}")
    print(f"Prompt: {args.prompt}")
    print(f"\nThe pipeline will now process this file automatically.")
    print(f"Poll for status at: GET /api/runs/<run_id>")


if __name__ == "__main__":
    main()
