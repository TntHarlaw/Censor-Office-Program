from concurrent.futures import ThreadPoolExecutor, as_completed

from Gens import GROUP_ID, get_group_members, get_json, parse_group_id


COLLEGE_LOOKUP_WORKERS = 3


def _check_college_member(member):
	user = member.get("user", {})
	user_id = user.get("userId")
	username = user.get("username", "Unknown user")
	target_role = member.get("role", {})
	role_section = (
		target_role.get("name", "Unknown group role"),
		target_role.get("rank", "?"),
	)

	if user_id is None:
		return role_section, (
			username,
			"could not read user ID",
			-1,
			False,
		)

	memberships = get_json(
		f"https://groups.roblox.com/v2/users/{user_id}/groups/roles"
	).get("data", [])
	reference_members = [
		item for item in memberships
		if item.get("group", {}).get("id") == GROUP_ID
	]
	if reference_members:
		reference_roles = ", ".join(
			(item.get("role") or {}).get("name", "Unknown rank")
			for item in reference_members
		)
		reference_sort_rank = max(
			(item.get("role") or {}).get("rank", 0)
			for item in reference_members
		)
		not_in_reference_group = False
	else:
		reference_roles = "not in The Roman Empire"
		reference_sort_rank = -1
		not_in_reference_group = True

	return role_section, (
		username,
		reference_roles,
		reference_sort_rank,
		not_in_reference_group,
	)


def check_college_group(group_id, progress_callback=None):
	members = get_group_members(group_id)
	if not members:
		return {
			"message": "No members found in that group.",
			"checked_count": 0,
			"skipped_count": 0,
			"groups": [],
		}

	members_to_check = [
		member for member in members
		if "declined" not in (
			member.get("role", {}).get("name") or ""
		).casefold()
	]
	members_to_check.sort(
		key=lambda member: member.get("role", {}).get("rank", 0),
		reverse=True,
	)
	skipped_count = len(members) - len(members_to_check)
	if not members_to_check:
		return {
			"message": "No non-declined members found in that group.",
			"checked_count": 0,
			"skipped_count": skipped_count,
			"groups": [],
		}

	member_results = [None] * len(members_to_check)
	checked_count = 0
	members_by_role = {}
	with ThreadPoolExecutor(max_workers=COLLEGE_LOOKUP_WORKERS) as executor:
		futures = {
			executor.submit(_check_college_member, member): index
			for index, member in enumerate(members_to_check)
		}
		for future in as_completed(futures):
			member_results[futures[future]] = future.result()
			checked_count += 1
			if progress_callback is not None:
				progress_callback(
					checked_count, len(members_to_check), skipped_count
				)

	for role_section, result in member_results:
		members_by_role.setdefault(role_section, []).append(result)

	return {
		"message": None,
		"checked_count": len(members_to_check),
		"skipped_count": skipped_count,
		"groups": [
			{
				"role_name": role_name,
				"role_rank": role_rank,
				"members": [
					{
						"username": username,
						"reference_roles": reference_roles,
						"not_in_reference_group": not_in_reference_group,
					}
					for username, reference_roles, _, not_in_reference_group
					in sorted(
						results,
						key=lambda result: result[2],
						reverse=True,
					)
				],
			}
			for (role_name, role_rank), results in members_by_role.items()
		],
	}


def parse_college_group_id(group_input):
	return parse_group_id(group_input)
