from contextlib import closing
import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path


DATABASE_NAME = "history.sqlite3"


def database_path_for(database_root):
	return Path(database_root) / "Citizenship" / DATABASE_NAME


def _ensure_schema(connection):
	connection.executescript(
		"""
		CREATE TABLE IF NOT EXISTS comparisons (
			id INTEGER PRIMARY KEY,
			checked_at TEXT NOT NULL,
			board_url TEXT NOT NULL,
			group_id INTEGER NOT NULL,
			comparison_type TEXT NOT NULL DEFAULT 'comparison',
			missing_from_roblox_count INTEGER NOT NULL,
			missing_from_trello_count INTEGER NOT NULL
		);
		CREATE TABLE IF NOT EXISTS comparison_ranks (
			comparison_id INTEGER NOT NULL
				REFERENCES comparisons(id) ON DELETE CASCADE,
			rank_order INTEGER NOT NULL,
			role_name TEXT NOT NULL,
			role_rank INTEGER NOT NULL,
			trello_count INTEGER NOT NULL,
			roblox_count INTEGER NOT NULL,
			PRIMARY KEY (comparison_id, rank_order)
		);
		CREATE TABLE IF NOT EXISTS comparison_differences (
			comparison_id INTEGER NOT NULL,
			rank_order INTEGER NOT NULL,
			username TEXT NOT NULL,
			missing_from TEXT NOT NULL,
			found_in_rank TEXT,
			trello_username TEXT,
			FOREIGN KEY (comparison_id, rank_order)
				REFERENCES comparison_ranks(comparison_id, rank_order)
				ON DELETE CASCADE,
			PRIMARY KEY (comparison_id, rank_order, username, missing_from)
		);
		CREATE TABLE IF NOT EXISTS comparison_duplicates (
			comparison_id INTEGER NOT NULL
				REFERENCES comparisons(id) ON DELETE CASCADE,
			duplicate_order INTEGER NOT NULL,
			username TEXT NOT NULL,
			card_usernames TEXT NOT NULL,
			listed_ranks TEXT NOT NULL,
			kept_rank TEXT NOT NULL,
			duplicate_count INTEGER NOT NULL,
			PRIMARY KEY (comparison_id, duplicate_order)
		);
		"""
	)
	comparison_columns = {
		row[1]
		for row in connection.execute("PRAGMA table_info(comparisons)")
	}
	if "comparison_type" not in comparison_columns:
		connection.execute(
			"ALTER TABLE comparisons ADD COLUMN comparison_type "
			"TEXT NOT NULL DEFAULT 'comparison'"
		)
	columns = {
		row[1]
		for row in connection.execute(
			"PRAGMA table_info(comparison_differences)"
		)
	}
	if "found_in_rank" not in columns:
		connection.execute(
			"ALTER TABLE comparison_differences "
			"ADD COLUMN found_in_rank TEXT"
		)
	if "trello_username" not in columns:
		connection.execute(
			"ALTER TABLE comparison_differences "
			"ADD COLUMN trello_username TEXT"
		)


def save_comparison(database_root, result):
	database_path = database_path_for(database_root)
	database_path.parent.mkdir(parents=True, exist_ok=True)
	checked_at = datetime.now(timezone.utc).isoformat(timespec="seconds")
	missing_from_roblox_count = sum(
		len(rank["trello_only"]) for rank in result["ranks"]
	)
	missing_from_trello_count = sum(
		len(rank["roblox_only"]) for rank in result["ranks"]
	)

	with closing(sqlite3.connect(database_path)) as connection:
		connection.execute("PRAGMA foreign_keys = ON")
		with connection:
			_ensure_schema(connection)
			cursor = connection.execute(
				"""
				INSERT INTO comparisons (
					checked_at, board_url, group_id, comparison_type,
					missing_from_roblox_count, missing_from_trello_count
				) VALUES (?, ?, ?, ?, ?, ?)
				""",
				(
					checked_at,
					result["board_url"],
					result["group_id"],
					result.get("comparison_type", "comparison"),
					missing_from_roblox_count,
					missing_from_trello_count,
				),
			)
			comparison_id = cursor.lastrowid
			for rank_order, rank in enumerate(result["ranks"]):
				connection.execute(
					"""
					INSERT INTO comparison_ranks (
						comparison_id, rank_order, role_name, role_rank,
						trello_count, roblox_count
					) VALUES (?, ?, ?, ?, ?, ?)
					""",
					(
						comparison_id,
						rank_order,
						rank["role_name"],
						rank["role_rank"],
						rank["trello_count"],
						rank["roblox_count"],
					),
				)
				for difference in rank["trello_only"]:
					connection.execute(
						"""
						INSERT INTO comparison_differences (
							comparison_id, rank_order, username, missing_from,
							found_in_rank, trello_username
						) VALUES (?, ?, ?, ?, ?, ?)
						""",
						(
							comparison_id,
							rank_order,
							difference["username"],
							"Roblox",
							difference["found_in_rank"],
							difference.get("trello_username"),
						),
					)
				for difference in rank["roblox_only"]:
					connection.execute(
						"""
						INSERT INTO comparison_differences (
							comparison_id, rank_order, username, missing_from,
							found_in_rank, trello_username
						) VALUES (?, ?, ?, ?, ?, ?)
						""",
						(
							comparison_id,
							rank_order,
							difference["username"],
							"Trello",
							difference["found_in_rank"],
							difference.get("trello_username"),
						),
					)
			for duplicate_order, duplicate in enumerate(
				result.get("trello_duplicates", [])
			):
				connection.execute(
					"""
					INSERT INTO comparison_duplicates (
						comparison_id, duplicate_order, username,
						card_usernames, listed_ranks, kept_rank,
						duplicate_count
					) VALUES (?, ?, ?, ?, ?, ?, ?)
					""",
					(
						comparison_id,
						duplicate_order,
						duplicate["username"],
						json.dumps(duplicate["card_usernames"]),
						json.dumps(duplicate["listed_ranks"]),
						duplicate["kept_rank"],
						duplicate["duplicate_count"],
					),
				)

	return {
		"id": comparison_id,
		"database_path": str(database_path),
		"checked_at": checked_at,
		"comparison_type": result.get("comparison_type", "comparison"),
		"missing_from_roblox_count": missing_from_roblox_count,
		"missing_from_trello_count": missing_from_trello_count,
	}


def list_comparisons(database_root):
	database_path = database_path_for(database_root)
	if not database_path.exists():
		return []

	with closing(sqlite3.connect(database_path)) as connection:
		_ensure_schema(connection)
		connection.row_factory = sqlite3.Row
		rows = connection.execute(
			"""
			SELECT id, checked_at, board_url, group_id,
			       comparison_type, missing_from_roblox_count,
			       missing_from_trello_count,
			       (SELECT COUNT(*) FROM comparison_duplicates d
			        WHERE d.comparison_id = comparisons.id)
			       AS duplicate_count
			FROM comparisons
			ORDER BY id DESC
			"""
		).fetchall()
	return [
		{
			**dict(row),
			"database_path": str(database_path),
		}
		for row in rows
	]


def get_comparison(database_path, comparison_id):
	database_path = Path(database_path)
	if not database_path.exists():
		raise LookupError(
			f"Citizenship comparison {comparison_id} was not found."
		)

	with closing(sqlite3.connect(database_path)) as connection:
		_ensure_schema(connection)
		connection.row_factory = sqlite3.Row
		comparison = connection.execute(
			"""
			SELECT id, checked_at, board_url, group_id,
			       comparison_type, missing_from_roblox_count,
			       missing_from_trello_count
			FROM comparisons
			WHERE id = ?
			""",
			(comparison_id,),
		).fetchone()
		if comparison is None:
			raise LookupError(
				f"Citizenship comparison {comparison_id} was not found."
			)
		rank_rows = connection.execute(
			"""
			SELECT rank_order, role_name, role_rank, trello_count, roblox_count
			FROM comparison_ranks
			WHERE comparison_id = ?
			ORDER BY rank_order
			""",
			(comparison_id,),
		).fetchall()
		difference_rows = connection.execute(
			"""
			SELECT rank_order, username, missing_from, found_in_rank,
			       trello_username
			FROM comparison_differences
			WHERE comparison_id = ?
			ORDER BY rank_order, username COLLATE NOCASE
			""",
			(comparison_id,),
		).fetchall()
		duplicate_rows = connection.execute(
			"""
			SELECT username, card_usernames, listed_ranks, kept_rank,
			       duplicate_count
			FROM comparison_duplicates
			WHERE comparison_id = ?
			ORDER BY duplicate_order
			""",
			(comparison_id,),
		).fetchall()

	ranks = []
	for row in rank_rows:
		ranks.append(
			{
				"role_name": row["role_name"],
				"role_rank": row["role_rank"],
				"trello_count": row["trello_count"],
				"roblox_count": row["roblox_count"],
				"trello_only": [],
				"roblox_only": [],
			}
		)
	for row in difference_rows:
		destination = (
			"trello_only" if row["missing_from"] == "Roblox"
			else "roblox_only"
		)
		ranks[row["rank_order"]][destination].append(
			{
				"username": row["username"],
				"found_in_rank": row["found_in_rank"],
				"trello_username": row["trello_username"],
			}
		)

	return {
		**dict(comparison),
		"database_path": str(database_path),
		"ranks": ranks,
		"trello_duplicates": [
			{
				"username": row["username"],
				"card_usernames": json.loads(row["card_usernames"]),
				"listed_ranks": json.loads(row["listed_ranks"]),
				"kept_rank": row["kept_rank"],
				"duplicate_count": row["duplicate_count"],
			}
			for row in duplicate_rows
		],
	}


def delete_comparison(database_path, comparison_id):
	database_path = Path(database_path)
	if not database_path.exists():
		raise LookupError(
			f"Citizenship comparison {comparison_id} was not found."
		)

	with closing(sqlite3.connect(database_path)) as connection:
		connection.execute("PRAGMA foreign_keys = ON")
		with connection:
			_ensure_schema(connection)
			cursor = connection.execute(
				"DELETE FROM comparisons WHERE id = ?", (comparison_id,)
			)
			if cursor.rowcount == 0:
				raise LookupError(
					f"Citizenship comparison {comparison_id} was not found."
				)
