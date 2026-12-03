from contextlib import closing
import hashlib
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
import unicodedata


LEGACY_DATABASE_NAME = "group_check_history.sqlite3"
DATABASE_NAME = "history.sqlite3"
GENS_CATEGORIES = ("Patrician", "Equestrian", "Plebian", "Unofficial")
COLLEGE_CATEGORIES = ("Private", "State", "Unofficial")


def database_path_for(database_root, gens_name, checker_type="gens"):
	database_root = Path(database_root)
	normalized_name = unicodedata.normalize("NFKC", gens_name.strip())
	if not normalized_name:
		normalized_name = "Unnamed Gens"

	safe_name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", normalized_name)
	safe_name = safe_name.rstrip(" .")
	if not safe_name:
		safe_name = "Unnamed Gens"
	if safe_name.split(".", 1)[0].upper() in {
		"CON", "PRN", "AUX", "NUL",
		*(f"COM{number}" for number in range(1, 10)),
		*(f"LPT{number}" for number in range(1, 10)),
	}:
		safe_name = f"_{safe_name}"

	if safe_name != normalized_name or len(safe_name) > 80:
		name_hash = hashlib.sha256(
			normalized_name.casefold().encode("utf-8")
		).hexdigest()[:8]
		safe_name = f"{safe_name[:70]}-{name_hash}"
	folder_name = safe_name
	if checker_type == "college":
		return database_root / "Colleges" / folder_name / DATABASE_NAME
	return database_root / folder_name / DATABASE_NAME


def _ensure_schema(connection):
	connection.executescript(
		"""
		CREATE TABLE IF NOT EXISTS checks (
			id INTEGER PRIMARY KEY,
			group_id INTEGER NOT NULL,
			checked_at TEXT NOT NULL,
			checked_count INTEGER NOT NULL,
			skipped_count INTEGER NOT NULL,
			message TEXT,
			checker_type TEXT NOT NULL DEFAULT 'gens',
			gens_name TEXT NOT NULL DEFAULT '',
			group_url TEXT NOT NULL DEFAULT '',
			gens_category TEXT NOT NULL DEFAULT 'Unofficial'
		);
		CREATE TABLE IF NOT EXISTS check_members (
			check_id INTEGER NOT NULL REFERENCES checks(id) ON DELETE CASCADE,
			role_order INTEGER NOT NULL,
			member_order INTEGER NOT NULL,
			role_name TEXT NOT NULL,
			role_rank TEXT NOT NULL,
			username TEXT NOT NULL,
			reference_roles TEXT NOT NULL,
			not_in_reference_group INTEGER NOT NULL,
			PRIMARY KEY (check_id, role_order, member_order)
		);
		CREATE TABLE IF NOT EXISTS imported_checks (
			source_path TEXT NOT NULL,
			source_check_id INTEGER NOT NULL,
			target_check_id INTEGER NOT NULL,
			PRIMARY KEY (source_path, source_check_id)
		);
		"""
	)
	columns = {
		row[1] for row in connection.execute("PRAGMA table_info(checks)")
	}
	for column, definition in (
		("checker_type", "TEXT NOT NULL DEFAULT 'gens'"),
		("gens_name", "TEXT NOT NULL DEFAULT ''"),
		("group_url", "TEXT NOT NULL DEFAULT ''"),
		("gens_category", "TEXT NOT NULL DEFAULT 'Unofficial'"),
	):
		if column not in columns:
			connection.execute(f"ALTER TABLE checks ADD COLUMN {column} {definition}")


def _get_check(connection, database_path, check_id):
	check_row = connection.execute(
		"""
		SELECT id, group_id, checked_at, checked_count, skipped_count, message,
		       checker_type, gens_name, group_url, gens_category
		FROM checks
		WHERE id = ?
		""",
		(check_id,),
	).fetchone()
	if check_row is None:
		raise LookupError(f"Saved check {check_id} was not found.")

	member_rows = connection.execute(
		"""
		SELECT role_order, member_order, role_name, role_rank, username,
		       reference_roles, not_in_reference_group
		FROM check_members
		WHERE check_id = ?
		ORDER BY role_order, member_order
		""",
		(check_id,),
	).fetchall()

	groups = []
	for row in member_rows:
		if not groups or groups[-1]["role_order"] != row["role_order"]:
			try:
				role_rank = int(row["role_rank"])
			except ValueError:
				role_rank = row["role_rank"]
			groups.append(
				{
					"role_order": row["role_order"],
					"role_name": row["role_name"],
					"role_rank": role_rank,
					"members": [],
				}
			)
		groups[-1]["members"].append(
			{
				"username": row["username"],
				"reference_roles": row["reference_roles"],
				"not_in_reference_group": bool(row["not_in_reference_group"]),
			}
		)
	for group in groups:
		del group["role_order"]

	return {
		"id": check_row["id"],
		"database_path": str(database_path),
		"group_id": check_row["group_id"],
		"checked_at": check_row["checked_at"],
		"checked_count": check_row["checked_count"],
		"skipped_count": check_row["skipped_count"],
		"checker_type": check_row["checker_type"],
		"gens_name": check_row["gens_name"],
		"group_url": check_row["group_url"],
		"gens_category": check_row["gens_category"],
		"result": {
			"message": check_row["message"],
			"checked_count": check_row["checked_count"],
			"skipped_count": check_row["skipped_count"],
			"groups": groups,
		},
	}


def _list_database_checks(database_path):
	database_path = Path(database_path)
	if not database_path.exists():
		return []

	with closing(sqlite3.connect(database_path)) as connection, connection:
		_ensure_schema(connection)
		connection.row_factory = sqlite3.Row
		rows = connection.execute("SELECT id FROM checks ORDER BY id DESC").fetchall()
		return [
			_get_check(connection, database_path, row[0])
			for row in rows
		]


def _copy_legacy_check(database_root, source_path, archive_path, check):
	gens_name = check["gens_name"] or "Unnamed Gens"
	target_path = database_path_for(
		database_root, gens_name, check["checker_type"]
	)
	target_path.parent.mkdir(parents=True, exist_ok=True)
	source_key = str(Path(source_path).resolve())
	archive_key = str(Path(archive_path).resolve())

	with closing(sqlite3.connect(target_path)) as connection, connection:
		_ensure_schema(connection)
		imported = connection.execute(
			"""
			SELECT source_path
			FROM imported_checks
			WHERE source_path IN (?, ?) AND source_check_id = ?
			""",
			(source_key, archive_key, check["id"]),
		).fetchone()
		if imported is not None:
			if imported[0] != archive_key:
				connection.execute(
					"""
					UPDATE imported_checks
					SET source_path = ?
					WHERE source_path = ? AND source_check_id = ?
					""",
					(archive_key, imported[0], check["id"]),
				)
			return

		result = check["result"]
		cursor = connection.execute(
			"""
			INSERT INTO checks (
				group_id, checked_at, checked_count, skipped_count, message,
				checker_type, gens_name, group_url, gens_category
			) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
			""",
			(
				check["group_id"],
				check["checked_at"],
				result["checked_count"],
				result["skipped_count"],
				result["message"],
				check["checker_type"],
				check["gens_name"],
				check["group_url"],
				check["gens_category"],
			),
		)
		target_check_id = cursor.lastrowid
		for role_order, group in enumerate(result["groups"]):
			for member_order, member in enumerate(group["members"]):
				connection.execute(
					"""
					INSERT INTO check_members (
						check_id, role_order, member_order, role_name, role_rank,
						username, reference_roles, not_in_reference_group
					) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
					""",
					(
						target_check_id,
						role_order,
						member_order,
						group["role_name"],
						str(group["role_rank"]),
						member["username"],
						member["reference_roles"],
						int(member["not_in_reference_group"]),
					),
				)
		connection.execute(
			"""
			INSERT INTO imported_checks (source_path, source_check_id, target_check_id)
			VALUES (?, ?, ?)
			""",
			(archive_key, check["id"], target_check_id),
		)


def migrate_shared_history(database_root):
	database_root = Path(database_root)
	legacy_path = database_root / LEGACY_DATABASE_NAME
	if not legacy_path.exists():
		return

	backup_folder = database_root / "_legacy_backup"
	backup_folder.mkdir(parents=True, exist_ok=True)
	backup_path = backup_folder / LEGACY_DATABASE_NAME
	if backup_path.exists():
		timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
		counter = 1
		while True:
			backup_path = backup_folder / (
				f"group_check_history_{timestamp}_{counter}.sqlite3"
			)
			if not backup_path.exists():
				break
			counter += 1
	for check in _list_database_checks(legacy_path):
		_copy_legacy_check(database_root, legacy_path, backup_path, check)
	legacy_path.replace(backup_path)


def save_check(
	database_root, group_id, gens_name, group_url, result, gens_category,
	checker_type="gens",
):
	if checker_type not in {"gens", "college"}:
		raise ValueError(f"Unknown checker type: {checker_type}")
	categories = (
		COLLEGE_CATEGORIES if checker_type == "college" else GENS_CATEGORIES
	)
	if gens_category not in categories:
		checker_label = "College" if checker_type == "college" else "Gens"
		raise ValueError(f"Unknown {checker_label} category: {gens_category}")

	database_root = Path(database_root)
	migrate_shared_history(database_root)
	database_path = database_path_for(database_root, gens_name, checker_type)
	database_path.parent.mkdir(parents=True, exist_ok=True)
	checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

	with closing(sqlite3.connect(database_path)) as connection, connection:
		_ensure_schema(connection)
		connection.execute(
			"UPDATE checks SET gens_category = ?", (gens_category,)
		)
		cursor = connection.execute(
			"""
			INSERT INTO checks (
				group_id, checked_at, checked_count, skipped_count, message,
				checker_type, gens_name, group_url, gens_category
			) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
			""",
			(
				group_id,
				checked_at,
				result["checked_count"],
				result["skipped_count"],
				result["message"],
				checker_type,
				gens_name,
				group_url,
				gens_category,
			),
		)
		check_id = cursor.lastrowid
		for role_order, group in enumerate(result["groups"]):
			for member_order, member in enumerate(group["members"]):
				connection.execute(
					"""
					INSERT INTO check_members (
						check_id, role_order, member_order, role_name, role_rank,
						username, reference_roles, not_in_reference_group
					) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
					""",
					(
						check_id,
						role_order,
						member_order,
						group["role_name"],
						str(group["role_rank"]),
						member["username"],
						member["reference_roles"],
						int(member["not_in_reference_group"]),
					),
				)

	return {"id": check_id, "checked_at": checked_at}


def list_checks(database_root):
	database_root = Path(database_root)
	migrate_shared_history(database_root)
	checks = []
	if database_root.exists():
		for folder in database_root.iterdir():
			if not folder.is_dir():
				continue
			if folder.name == "Colleges":
				checks.extend(
					_list_database_checks(folder / DATABASE_NAME)
				)
				for college_folder in folder.iterdir():
					if college_folder.is_dir():
						checks.extend(
							_list_database_checks(
								college_folder / DATABASE_NAME
							)
						)
			else:
				checks.extend(
					_list_database_checks(folder / DATABASE_NAME)
				)
	return sorted(
		checks,
		key=lambda check: datetime.fromisoformat(
			check["checked_at"]
		).timestamp(),
		reverse=True,
	)


def get_check(database_path, check_id):
	database_path = Path(database_path)
	if not database_path.exists():
		raise LookupError(f"Saved check {check_id} was not found.")

	with closing(sqlite3.connect(database_path)) as connection, connection:
		_ensure_schema(connection)
		connection.row_factory = sqlite3.Row
		return _get_check(connection, database_path, check_id)


def _delete_archived_check(database_path, check_id, database_root):
	database_path = Path(database_path)
	backup_folder = (Path(database_root) / "_legacy_backup").resolve()
	if database_path.parent.resolve() != backup_folder or not database_path.exists():
		return

	with closing(sqlite3.connect(database_path)) as connection, connection:
		_ensure_schema(connection)
		connection.execute(
			"DELETE FROM check_members WHERE check_id = ?", (check_id,)
		)
		connection.execute("DELETE FROM checks WHERE id = ?", (check_id,))
		remaining_checks = connection.execute(
			"SELECT count(*) FROM checks"
		).fetchone()[0]

	if remaining_checks:
		return

	for suffix in ("-journal", "-wal", "-shm"):
		sidecar = database_path.with_name(database_path.name + suffix)
		if sidecar.exists():
			sidecar.unlink()
	database_path.unlink()
	try:
		database_path.parent.rmdir()
	except OSError:
		if not database_path.parent.exists():
			raise
		if not any(database_path.parent.iterdir()):
			raise


def delete_check(database_path, check_id):
	database_path = Path(database_path)
	if not database_path.exists():
		raise LookupError(f"Saved check {check_id} was not found.")

	database_root = database_path.parent.parent
	if database_path.parent.parent.name == "Colleges":
		database_root = database_path.parent.parent.parent
	with closing(sqlite3.connect(database_path)) as connection:
		connection.execute("PRAGMA foreign_keys = ON")
		with connection:
			_ensure_schema(connection)
			exists = connection.execute(
				"SELECT 1 FROM checks WHERE id = ?", (check_id,)
			).fetchone()
			if exists is None:
				raise LookupError(f"Saved check {check_id} was not found.")
			imported_checks = connection.execute(
				"""
				SELECT source_path, source_check_id
				FROM imported_checks
				WHERE target_check_id = ?
				""",
				(check_id,),
			).fetchall()

			connection.execute(
				"DELETE FROM check_members WHERE check_id = ?", (check_id,)
			)
			connection.execute("DELETE FROM checks WHERE id = ?", (check_id,))
			connection.execute(
				"DELETE FROM imported_checks WHERE target_check_id = ?",
				(check_id,),
			)
			remaining_checks = connection.execute(
				"SELECT count(*) FROM checks"
			).fetchone()[0]

	for source_path, source_check_id in imported_checks:
		_delete_archived_check(source_path, source_check_id, database_root)

	if remaining_checks:
		return {"database_removed": False, "folder_removed": False}

	for suffix in ("-journal", "-wal", "-shm"):
		sidecar = database_path.with_name(database_path.name + suffix)
		if sidecar.exists():
			sidecar.unlink()
	database_path.unlink()
	try:
		database_path.parent.rmdir()
	except OSError:
		if not database_path.parent.exists():
			raise
		if not any(database_path.parent.iterdir()):
			raise
		return {"database_removed": True, "folder_removed": False}

	return {"database_removed": True, "folder_removed": True}
