# Copyright (c) 2026, Huf and contributors
# For license information, please see license.txt

import json
import os
import shutil
import zipfile

import frappe
from frappe import _
from frappe.utils import cint

# T-54: decompression-bomb guards for the bulk zip-upload path. The size cap
# is overridable per site via site_config.json ("huf.bulk.max_uncompressed_bytes");
# the member-count cap is a module constant.
DEFAULT_MAX_UNCOMPRESSED_BYTES = 512 * 1024 * 1024  # 512 MB
DEFAULT_MAX_ZIP_MEMBERS = 1000


def _max_uncompressed_bytes() -> int:
	value = cint(frappe.conf.get("huf.bulk.max_uncompressed_bytes"))
	return value or DEFAULT_MAX_UNCOMPRESSED_BYTES


def _validate_zip_size(zf: zipfile.ZipFile):
	"""Reject an archive that would decompress past the configured caps.

	Checked against the declared uncompressed sizes in the central directory
	*before* any member is extracted. (A central directory can lie about
	sizes, but zipfile itself enforces the declared sizes/CRC during read, so
	this is the standard pre-extraction guard; zip-slip is handled separately
	by CPython's own member-name sanitization.)
	"""
	members = zf.infolist()

	if len(members) > DEFAULT_MAX_ZIP_MEMBERS:
		frappe.throw(
			_("Zip archive contains {0} members, which exceeds the limit of {1}").format(
				len(members), DEFAULT_MAX_ZIP_MEMBERS
			),
			frappe.ValidationError,
		)

	max_bytes = _max_uncompressed_bytes()
	total_uncompressed = sum(info.file_size for info in members)
	if total_uncompressed > max_bytes:
		frappe.throw(
			_("Zip archive decompresses to {0} bytes, which exceeds the limit of {1}").format(
				total_uncompressed, max_bytes
			),
			frappe.ValidationError,
		)


def _check_write_access(knowledge_source: str):
	"""Bulk-importing into a Knowledge Source should require the same
	permission as editing it directly -- Ingestion Job itself is inserted
	with ignore_permissions=True throughout this module (it's a
	system-managed job record, not something users create directly), so this
	is the actual permission gate for these endpoints.
	"""
	frappe.has_permission("Knowledge Source", doc=knowledge_source, ptype="write", throw=True)


@frappe.whitelist()
def start_upload_import(knowledge_source: str, files: str):
	"""Start an ingestion job from files already uploaded via Frappe's file upload."""
	_check_write_access(knowledge_source)

	if isinstance(files, str):
		files = json.loads(files)

	job = frappe.new_doc("Ingestion Job")
	job.knowledge_source = knowledge_source
	job.source_kind = "Upload"
	job.insert(ignore_permissions=True)

	temp_dir = frappe.get_site_path("private", "files", "bulk_import", job.name)
	os.makedirs(temp_dir, exist_ok=True)

	for file_url in files:
		try:
			# Newest record wins when several File records share a URL
			# (mirrors the OCR tool's disambiguation rule).
			file_doc = frappe.get_doc(
				"File",
				frappe.get_all(
					"File",
					filters={"file_url": file_url},
					fields=["name"],
					order_by="creation desc",
					limit=1,
				)[0].name,
			)
		except (IndexError, frappe.DoesNotExistError):
			frappe.throw(
				f"No file record found for URL '{file_url}'. Upload the file first.",
				title="Bulk Import File Not Found",
			)
		src_path = file_doc.get_full_path()
		dest_path = os.path.join(temp_dir, file_doc.file_name)
		shutil.copy(src_path, dest_path)

		if dest_path.lower().endswith(".zip"):
			with zipfile.ZipFile(dest_path) as zf:
				_validate_zip_size(zf)
				zf.extractall(temp_dir)
			os.remove(dest_path)

	job.db_set("directory_path", temp_dir)
	job.reload()
	job.start()

	return {"ingestion_job": job.name}


@frappe.whitelist()
def start_directory_import(knowledge_source: str, directory_path: str):
	"""Start an ingestion job from a directory already reachable on the server."""
	_check_write_access(knowledge_source)

	job = frappe.new_doc("Ingestion Job")
	job.knowledge_source = knowledge_source
	job.source_kind = "Directory"
	job.directory_path = directory_path
	job.insert(ignore_permissions=True)
	job.start()

	return {"ingestion_job": job.name}


@frappe.whitelist()
def start_s3_import(knowledge_source: str, bucket: str, prefix: str = ""):
	"""Start an ingestion job from an S3 bucket/prefix."""
	_check_write_access(knowledge_source)

	job = frappe.new_doc("Ingestion Job")
	job.knowledge_source = knowledge_source
	job.source_kind = "S3"
	job.s3_bucket = bucket
	job.s3_prefix = prefix
	job.insert(ignore_permissions=True)
	job.start()

	return {"ingestion_job": job.name}


@frappe.whitelist()
def start_sftp_import(knowledge_source: str, sftp_connection: str, root_path: str):
	"""Start an ingestion job from an SFTP connection."""
	_check_write_access(knowledge_source)

	job = frappe.new_doc("Ingestion Job")
	job.knowledge_source = knowledge_source
	job.source_kind = "SFTP"
	job.sftp_connection = sftp_connection
	job.sftp_root_path = root_path
	job.insert(ignore_permissions=True)
	job.start()

	return {"ingestion_job": job.name}


@frappe.whitelist()
def get_job_progress(ingestion_job: str, offset: int = 0, limit: int = 50):
	"""Return progress counters plus one page of failed items for an Ingestion Job.

	T-58: `items` is one page of the failed-items list -- pass `offset`/`limit`
	to page through all failures of a large batch (limit is capped at 200).
	The response also carries `total_failed` and the `offset` actually used so
	callers know when they have reached the end.
	"""
	from huf.huf.doctype.ingestion_job.ingestion_job import get_progress as _get_progress

	doc = frappe.get_doc("Ingestion Job", ingestion_job)
	frappe.has_permission("Knowledge Source", doc=doc.knowledge_source, ptype="read", throw=True)
	progress = _get_progress(ingestion_job)

	# Whitelisted args arrive as strings over HTTP; cint coerces and clamps.
	offset = max(cint(offset), 0)
	limit = min(max(cint(limit), 1), 200)

	failed_rows = [row for row in doc.items if row.status == "Failed"]
	progress["total_failed"] = len(failed_rows)
	progress["offset"] = offset
	progress["items"] = [
		{
			"external_path": row.external_path,
			"status": row.status,
			"error_message": row.error_message,
		}
		for row in failed_rows[offset : offset + limit]
	]

	return progress
