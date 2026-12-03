# Checker Programs - Roblox Group Rank Checker
import json
import re
import sys

from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen
# Constants
GROUP_ID = 6124305
PAGE_SIZE = 100
RED = "\033[91m" if sys.stdout is not None and sys.stdout.isatty() else ""
ORANGE = "\033[38;5;208m" if sys.stdout is not None and sys.stdout.isatty() else ""
RESET = "\033[0m" if sys.stdout is not None and sys.stdout.isatty() else ""
# Helper function to make a GET request and parse the JSON response
def get_json(url, payload=None):
	data = json.dumps(payload).encode("utf-8") if payload is not None else None
	headers = {"User-Agent": "RobloxGroupRankChecker/1.0"}
	if data is not None:
		headers["Content-Type"] = "application/json"
	request = Request(url, data=data, headers=headers)
	with urlopen(request, timeout=15) as response:
		return json.load(response)
	
# Fetching all group members with pagination

def get_group_members(group_id):
	members = []
	cursor = None

	while True:
		params = {"limit": PAGE_SIZE, "sortOrder": "Asc"}
		if cursor:
			params["cursor"] = cursor
		try:
			result = get_json(
				f"https://groups.roblox.com/v1/groups/{group_id}/users?"
				f"{urlencode(params)}"
			)
		except HTTPError as error:
			if error.code != 400:
				raise
			return get_group_members_v2(group_id)
		members.extend(result.get("data", []))
		cursor = result.get("nextPageCursor")
		if not cursor:
			return members


def get_group_members_v2(group_id):
	group_roles = get_json(
		f"https://groups.roblox.com/v1/groups/{group_id}/roles"
	).get("roles", [])
	base_role = next(
		(role for role in group_roles if role.get("isBase")),
		{"name": "Unknown group role", "rank": 0},
	)
	members = []
	cursor = None

	while True:
		params = {"limit": PAGE_SIZE, "sortOrder": "Asc"}
		if cursor:
			params["cursor"] = cursor
		result = get_json(
			f"https://groups.roblox.com/v2/groups/{group_id}/users?"
			f"{urlencode(params)}"
		)
		for member in result.get("data", []):
			roles = member.get("roles") or []
			role = max(
				roles,
				key=lambda item: item.get("rank") or 0,
				default=base_role,
			)
			members.append(
				{
					"user": member.get("user", {}),
					"role": role,
				}
			)
		cursor = result.get("nextPageCursor")
		if not cursor:
			return members
		
# Getting Group ID from user input, which can be either a numeric ID or a group URL

def parse_group_id(group_input):
	if group_input.isdecimal():
		group_id = int(group_input)
		return group_id if group_id > 0 else None

	match = re.search(r"/(?:communities|groups)/(\d+)(?:/|$)", group_input, re.IGNORECASE)
	return int(match.group(1)) if match else None

# Checking group members against the reference group (The Roman Empire)

def check_group(group_id, progress_callback=None):
	members = get_group_members(group_id)
	if not members:
		return {
			"message": "No members found in that group.",
			"checked_count": 0,
			"skipped_count": 0,
			"groups": [],
		}
	
# Filtering out members with declined roles and sorting by role rank

	members_to_check = [
		member for member in members
		if "declined" not in (member.get("role", {}).get("name") or "").casefold()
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
# Grouping members by their role in the target group and checking their roles in the reference group

	members_by_role = {}
	for checked_count, member in enumerate(members_to_check, start=1):
		user = member.get("user", {})
		user_id = user.get("userId")
		username = user.get("username", "Unknown user")
		target_role = member.get("role", {})
		target_role_name = target_role.get("name", "Unknown group role")
		target_role_rank = target_role.get("rank", "?")
		role_section = (target_role_name, target_role_rank)

		if user_id is None:
			reference_roles = "could not read user ID"
			reference_sort_rank = -1
			not_in_reference_group = False
		else:
			memberships = get_json(
				f"https://groups.roblox.com/v2/users/{user_id}/groups/roles"
			).get("data", [])
			reference_members = [
				item for item in memberships
				if item.get("group", {}).get("id") == GROUP_ID
			]
			if reference_members:
				reference_role_data = [
					(item.get("role") or {}).get("name", "Unknown rank")
					for item in reference_members
				]
				reference_roles = ", ".join(reference_role_data)
				reference_sort_rank = max(
					(item.get("role") or {}).get("rank", 0)
					for item in reference_members
				)
				not_in_reference_group = False
			else:
				reference_roles = "not in The Roman Empire"
				reference_sort_rank = -1
				not_in_reference_group = True
		members_by_role.setdefault(role_section, []).append(
			(username, reference_roles, reference_sort_rank, not_in_reference_group)
		)
		if progress_callback is not None:
			progress_callback(
				checked_count,
				len(members_to_check),
				skipped_count,
			)

# Returning the results in a structured format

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
					for username, reference_roles, _, not_in_reference_group in sorted(
						results, key=lambda result: result[2], reverse=True
					)
				],
			}
			for (role_name, role_rank), results in members_by_role.items()
		],
	}

# Main function to run the group checker
def main():
	group_input = input("Enter a Roblox group ID or group URL to check: ").strip()
	group_id = parse_group_id(group_input)
	if group_id is None:
		print("Please enter a valid Roblox group ID or group URL.")
		return

	def report_progress(checked_count, total_count, skipped_count):
		if checked_count == 1:
			print(
				f"Checking {total_count} group members against "
				f"The Roman Empire (skipping {skipped_count} with "
				"declined roles)..."
			)

	try:
		result = check_group(group_id, report_progress)
	except (HTTPError, URLError, TimeoutError, json.JSONDecodeError) as error:
		print(f"Roblox API request failed: {error}")
		return

	if result["message"]:
		print(result["message"])
		return

	for group in result["groups"]:
		print(
			f"\n=== {group['role_name']} "
			f"(group rank {group['role_rank']}) ==="
		)
		username_width = max(
			len("Username"),
			max(len(member["username"]) for member in group["members"]),
		)
		print(f"{'Username':<{username_width}}  Reference group role(s)")
		print(f"{'-' * username_width}  ------------------------")
		for member in group["members"]:
			reference_roles = member["reference_roles"]
			if member["not_in_reference_group"]:
				reference_roles = f"{RED}{reference_roles}{RESET}"
			elif any(
				role.strip().casefold() == "provincial"
				for role in reference_roles.split(",")
			):
				reference_roles = f"{ORANGE}{reference_roles}{RESET}"
			print(f"{member['username']:<{username_width}}  {reference_roles}")

# Entry point for the script
if __name__ == "__main__":
	main()