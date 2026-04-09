"""
Dev/test helper: upload a CSV to the 'uploads' container with an x-prompt metadata tag.
Usage: python scripts/upload_test_csv.py --file tests/fixtures/sample_invoices.csv --prompt "Normalize vendors, convert to USD, flag invoices over 50000"
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))

from dotenv import load_dotenv
load_dotenv("local.settings.json", override=True)

from azure.storage.blob import BlobServiceClient, ContentSettings

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--file", required=True, help="Path to CSV file")
    parser.add_argument("--prompt", default="Extract, clean, and validate this invoice data.", help="ETL prompt")
    parser.add_argument("--container", default="uploads")
    args = parser.parse_args()

    conn_str = os.environ.get("STORAGE_CONNECTION_STRING", "")
    if not conn_str:
        print("ERROR: STORAGE_CONNECTION_STRING not set in environment or local.settings.json")
        sys.exit(1)

    svc = BlobServiceClient.from_connection_string(conn_str)
    blob_name = os.path.basename(args.file)

    with open(args.file, "rb") as f:
        data = f.read()

    blob_client = svc.get_blob_client(container=args.container, blob=blob_name)
    blob_client.upload_blob(
        data,
        overwrite=True,
        metadata={"x-prompt": args.prompt},
        content_settings=ContentSettings(content_type="text/csv"),
    )
    print(f"Uploaded '{blob_name}' to container '{args.container}'")
    print(f"Prompt: {args.prompt}")


if __name__ == "__main__":
    main()
