from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import json
import math
import os
import re
import threading
import time
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


TRELLO_BOARD_ID = "609860d5d532df6606603fb4"
TRELLO_BOARD_URL = "https://trello.com/b/iM29K1b3/rome-citizenship-processing"
TRELLO_API_KEY = os.environ.get("TRELLO_API_KEY", "YOUR_TRELLO_API_KEY").strip()
ROBLOX_GROUP_ID = 6124305
APPROVED_RANKS = ("Plebeian", "Equestrian", "Patrician")
PAGE_SIZE = 100
PROFILE_ID_PATTERN = re.compile(
	r"https?://(?:www\.)?roblox\.com/users/(\d+)(?:/profile)?",
	re.IGNORECASE,
)
RANK_PRIORITY = {
	rank_name: rank_index
	for rank_index, rank_name in enumerate(APPROVED_RANKS)
}
OTHER_ROLE_LOOKUP_WORKERS = 3
MIN_REQUEST_INTERVAL_SECONDS = 0.25
MAX_429_RETRIES = 7
MAX_RETRY_AFTER_SECONDS = 180
MAX_RETRY_BACKOFF_SECONDS = 60
MAX_TOTAL_RETRY_WAIT_SECONDS = 300
_request_schedule_lock = threading.Lock()
_next_request_time = 0.0


def is_trello_configured():
	return bool(
		TRELLO_API_KEY
		and TRELLO_API_KEY != "YOUR_TRELLO_API_KEY"
	)


def _wait_for_request_slot():
	global _next_request_time
	with _request_schedule_lock:
		delay = _next_request_time - time.monotonic()
		if delay > 0:
			time.sleep(delay)
		_next_request_time = (
			time.monotonic() + MIN_REQUEST_INTERVAL_SECONDS
		)


def _defer_requests(delay):
	global _next_request_time
	with _request_schedule_lock:
		_next_request_time = max(
			_next_request_time, time.monotonic() + delay
		)


def _retry_after_seconds(error):
	headers = error.headers or {}
	retry_after = headers.get("Retry-After")
	if not retry_after:
		return None
	try:
		delay = float(retry_after)
	except (TypeError, ValueError):
		try:
			retry_at = parsedate_to_datetime(retry_after)
		except (TypeError, ValueError, OverflowError):
			return None
		if retry_at.tzinfo is None:
			retry_at = retry_at.replace(tzinfo=timezone.utc)
		delay = (retry_at - datetime.now(timezone.utc)).total_seconds()
	if not math.isfinite(delay):
		return None
	return max(0, delay)


def get_json(url, progress_callback=None, api_token=None):
	if api_token:
		separator = "&" if "?" in url else "?"
		url += separator + urlencode(
			{"key": TRELLO_API_KEY, "token": api_token}
		)
	request = Request(
		url,
		headers={"User-Agent": "CensorCitizenshipRosterChecker/1.0"},
	)
	total_retry_wait = 0
	for attempt in range(MAX_429_RETRIES + 1):
		_wait_for_request_slot()
		try:
			with urlopen(request, timeout=30) as response:
				return json.load(response)
		except HTTPError as error:
			if error.code != 429 or attempt == MAX_429_RETRIES:
				raise
			delay = _retry_after_seconds(error)
			if delay is None:
				delay = min(2 ** attempt, MAX_RETRY_BACKOFF_SECONDS)
			delay = max(delay, MIN_REQUEST_INTERVAL_SECONDS)
			if (
				delay > MAX_RETRY_AFTER_SECONDS
				or total_retry_wait + delay
				> MAX_TOTAL_RETRY_WAIT_SECONDS
			):
				raise
			total_retry_wait += delay
			_defer_requests(delay)
			if progress_callback is not None:
				host = urlsplit(url).netloc or "Remote API"
				progress_callback(
					f"{host} rate-limited the check; retrying in "
					f"{delay:.0f} seconds "
					f"({attempt + 1}/{MAX_429_RETRIES})."
				)


def get_trello_authorization_url():
	if not is_trello_configured():
		raise RuntimeError(
			"Trello API key is not configured. Set the TRELLO_API_KEY "
			"environment variable to enable Trello access."
		)
	return "https://trello.com/1/authorize?" + urlencode(
		{
			"expiration": "30days",
			"scope": "read,write",
			"response_type": "token",
			"key": TRELLO_API_KEY,
		}
	)


def _trello_api_request(method, endpoint, params, api_token):
	query = dict(params)
	query.update({"key": TRELLO_API_KEY, "token": api_token})
	url = f"https://api.trello.com/1/{endpoint}?{urlencode(query)}"
	request = Request(
		url,
		data=b"" if method in {"POST", "PUT"} else None,
		headers={
			"Accept": "application/json",
			"User-Agent": "CensorCitizenshipRosterChecker/1.0",
		},
		method=method,
	)
	_wait_for_request_slot()
	try:
		with urlopen(request, timeout=30) as response:
			body = response.read()
	except HTTPError as error:
		raise RuntimeError(
			f"Trello API request failed with HTTP {error.code} "
			f"({error.reason})."
		) from error
	if not body:
		return {}
	return json.loads(body.decode("utf-8"))


def _get_approved_trello_users(progress_callback, api_token=None):
	if not api_token:
		raise ValueError("A Trello API token is required.")
	lists = get_json(
		f"https://api.trello.com/1/boards/{TRELLO_BOARD_ID}/lists?"
		"filter=open&fields=id,name,closed",
		progress_callback,
		api_token,
	)
	if not isinstance(lists, list):
		raise ValueError("Trello returned an invalid board list response.")
	if progress_callback is not None:
		progress_callback("Loaded Trello board lists.")

	lists_by_name = {
		item.get("name", "").strip().casefold(): item
		for item in lists
		if not item.get("closed")
	}
	result = {}
	for rank_name in APPROVED_RANKS:
		list_name = f"APPROVED {rank_name} CITIZENSHIP"
		trello_list = lists_by_name.get(list_name.casefold())
		if trello_list is None:
			raise ValueError(f"Trello list was not found: {list_name}")

		cards_url = (
			f"https://api.trello.com/1/lists/{trello_list['id']}/cards?"
			"filter=open&fields=id,name,closed,desc,pos,shortUrl&attachments=true"
			"&attachment_fields=url"
		)
		cards = get_json(cards_url, progress_callback, api_token)
		if not isinstance(cards, list):
			raise ValueError(f"Trello returned invalid cards for {list_name}.")

		users = []
		for card in cards:
			if card.get("closed"):
				continue
			username = (card.get("name") or "").strip()
			if not username or username.casefold() == rank_name.casefold():
				continue
			profile_sources = [card.get("desc") or ""]
			attachments = card.get("attachments") or []
			profile_sources.extend(
				attachment.get("url", "")
				for attachment in attachments
				if isinstance(attachment, dict)
			)
			profile_match = None
			for source in profile_sources:
				if isinstance(source, str):
					profile_match = PROFILE_ID_PATTERN.search(source)
					if profile_match is not None:
						break
			users.append(
				{
					"card_id": card["id"],
					"list_id": trello_list["id"],
					"username": username,
					"user_id": (
						int(profile_match.group(1))
						if profile_match is not None
						else None
					),
					"rank_name": rank_name,
					"position": card.get("pos"),
					"short_url": card.get("shortUrl"),
				}
			)
		result[rank_name] = users
		if progress_callback is not None:
			progress_callback(
				f"Loaded {len(users)} cards from {list_name}."
			)
	return result


def _get_roblox_roles(progress_callback=None):
	result = get_json(
		f"https://groups.roblox.com/v1/groups/{ROBLOX_GROUP_ID}/roles",
		progress_callback,
	)
	roles = result.get("roles")
	if not isinstance(roles, list):
		raise ValueError("Roblox returned an invalid group-ranks response.")
	return {
		role.get("name", "").strip().casefold(): role
		for role in roles
		if role.get("name")
	}


def _get_roblox_users(role_id, role_name, progress_callback):
	users = {}
	cursor = None
	seen_cursors = set()
	page_number = 0
	while True:
		params = {
			"limit": PAGE_SIZE,
			"sortOrder": "Asc",
			"roleSetId": role_id,
		}
		if cursor:
			params["cursor"] = cursor
		result = get_json(
			f"https://groups.roblox.com/v2/groups/{ROBLOX_GROUP_ID}/users?"
			f"{urlencode(params)}",
			progress_callback,
		)
		members = result.get("data")
		if not isinstance(members, list):
			raise ValueError(
				f"Roblox returned invalid members for the {role_name} rank."
			)
		for member in members:
			user = member.get("user") or {}
			username = (user.get("username") or "").strip()
			if not username:
				raise ValueError(
					f"Roblox returned a member without a username in the "
					f"{role_name} rank."
				)
			user_id = _normalise_user_id(
				user.get("userId") or user.get("id")
			)
			identity_key = (
				f"id:{user_id}"
				if user_id is not None
				else f"name:{username.casefold()}"
			)
			users.setdefault(
				identity_key,
				{
					"user_id": user_id,
					"username": username,
					"role_name": role_name,
				},
			)
		page_number += 1
		cursor = result.get("nextPageCursor")
		if not cursor:
			if progress_callback is not None:
				progress_callback(
					f"Loaded {len(users)} Roblox members in {role_name}."
				)
			return users
		if progress_callback is not None:
			progress_callback(
				f"Loaded page {page_number} of {role_name} members."
			)
		if cursor in seen_cursors:
			raise ValueError(
				f"Roblox repeated a page cursor while loading {role_name}."
			)
		seen_cursors.add(cursor)


def _normalise_user_id(user_id):
	if user_id is None or isinstance(user_id, bool):
		return None
	try:
		return int(user_id)
	except (TypeError, ValueError):
		return None


def _get_roman_empire_role(user_id, progress_callback=None):
	cursor = None
	seen_cursors = set()
	while True:
		params = {"limit": 100, "sortOrder": "Asc"}
		if cursor:
			params["cursor"] = cursor
		result = get_json(
			f"https://groups.roblox.com/v2/users/{user_id}/groups/roles?"
			f"{urlencode(params)}",
			progress_callback,
		)
		groups = result.get("data")
		if not isinstance(groups, list):
			raise ValueError(
				f"Roblox returned invalid group roles for user {user_id}."
			)
		for membership in groups:
			group = membership.get("group") or {}
			if _normalise_user_id(group.get("id")) == ROBLOX_GROUP_ID:
				return membership.get("role") or {}
		cursor = result.get("nextPageCursor")
		if not cursor:
			return None
		if cursor in seen_cursors:
			raise ValueError(
				f"Roblox repeated a group-role cursor for user {user_id}."
			)
		seen_cursors.add(cursor)


def _get_linked_user_details(user_id, progress_callback=None):
	try:
		profile = get_json(
			f"https://users.roblox.com/v1/users/{user_id}",
			progress_callback,
		)
	except HTTPError as error:
		if error.code == 404:
			return {"username": None, "role_name": None}
		raise

	username = (profile.get("name") or "").strip()
	if not username:
		raise ValueError(
			f"Roblox returned no current username for user {user_id}."
		)
	role = _get_roman_empire_role(user_id, progress_callback)
	return {
		"username": username,
		"role_name": role.get("name") if role else None,
	}


def _get_unmatched_linked_user_details(user_ids, progress_callback):
	if not user_ids:
		return {}

	details = {}
	if progress_callback is not None:
		progress_callback(
			f"Checking 0 of {len(user_ids)} linked Trello profiles "
			"against other Roblox roles."
		)
	with ThreadPoolExecutor(max_workers=OTHER_ROLE_LOOKUP_WORKERS) as executor:
		futures = {
			executor.submit(
				_get_linked_user_details, user_id, progress_callback
			): user_id
			for user_id in user_ids
		}
		for completed_count, future in enumerate(
			as_completed(futures), start=1
		):
			user_id = futures[future]
			details[user_id] = future.result()
			if progress_callback is not None:
				progress_callback(
					"Checked "
					f"{completed_count} of {len(user_ids)} linked Trello "
					"profiles against other Roblox roles."
				)
	return details


def _deduplicate_trello_users(trello_cards_by_rank, usernames_by_id):
	cards = []
	for rank_name in APPROVED_RANKS:
		for trello_card in trello_cards_by_rank[rank_name]:
			card = dict(trello_card)
			card["user_id"] = _normalise_user_id(card["user_id"])
			card["rank_name"] = rank_name
			card["current_username"] = usernames_by_id.get(card["user_id"])
			cards.append(card)

	parents = list(range(len(cards)))
	ids_by_root = [
		{card["user_id"]} if card["user_id"] is not None else set()
		for card in cards
	]

	def find(index):
		if parents[index] != index:
			parents[index] = find(parents[index])
		return parents[index]

	def union(first, second):
		first_root = find(first)
		second_root = find(second)
		if first_root == second_root:
			return
		if (
			ids_by_root[first_root]
			and ids_by_root[second_root]
			and ids_by_root[first_root].isdisjoint(
				ids_by_root[second_root]
			)
		):
			return
		parents[second_root] = first_root
		ids_by_root[first_root].update(ids_by_root[second_root])

	indices_by_id = {}
	indices_by_name = {}
	for index, card in enumerate(cards):
		user_id = card["user_id"]
		if user_id is not None:
			for previous in indices_by_id.get(user_id, ()):
				union(index, previous)
			indices_by_id.setdefault(user_id, []).append(index)

		names = {
			name.casefold()
			for name in (card["username"], card["current_username"])
			if name
		}
		for name in names:
			for previous in indices_by_name.get(name, ()):
				union(index, previous)
			indices_by_name.setdefault(name, []).append(index)

	grouped_cards = {}
	for index, card in enumerate(cards):
		grouped_cards.setdefault(find(index), []).append(card)

	users_by_rank = {rank_name: [] for rank_name in APPROVED_RANKS}
	duplicates = []
	for grouped_cards_for_user in grouped_cards.values():
		listed_ranks = sorted(
			{card["rank_name"] for card in grouped_cards_for_user},
			key=RANK_PRIORITY.__getitem__,
		)
		kept_rank = max(listed_ranks, key=RANK_PRIORITY.__getitem__)
		kept_cards = [
			card
			for card in grouped_cards_for_user
			if card["rank_name"] == kept_rank
		]
		representative = next(
			(
				card
				for card in kept_cards
				if card["current_username"]
			),
			kept_cards[0],
		)
		user_id = next(
			(
				card["user_id"]
				for card in grouped_cards_for_user
				if card["user_id"] is not None
			),
			None,
		)
		current_username = next(
			(
				card["current_username"]
				for card in grouped_cards_for_user
				if card["current_username"]
			),
			representative["username"],
		)
		trello_username = (
			representative["username"]
			if representative["username"].casefold()
			!= current_username.casefold()
			else None
		)
		user = {
			"username": current_username,
			"trello_username": trello_username,
			"user_id": user_id,
			"rank_name": kept_rank,
		}
		users_by_rank[kept_rank].append(user)

		if len(grouped_cards_for_user) > 1:
			card_usernames = list(
				dict.fromkeys(
					card["username"] for card in grouped_cards_for_user
				)
			)
			duplicates.append(
				{
					"username": current_username,
					"card_usernames": card_usernames,
					"cards": [
						{
							"card_id": card["card_id"],
							"list_id": card["list_id"],
							"name": card["username"],
							"rank_name": card["rank_name"],
							"position": card["position"],
							"short_url": card["short_url"],
						}
						for card in grouped_cards_for_user
					],
					"listed_ranks": listed_ranks,
					"kept_rank": kept_rank,
					"duplicate_count": len(grouped_cards_for_user),
				}
			)

	duplicates.sort(key=lambda item: item["username"].casefold())
	return users_by_rank, duplicates


def build_duplicate_action_plan(duplicates):
	plan = []
	for duplicate in duplicates:
		cards = duplicate.get("cards", [])
		if len(cards) < 2:
			raise ValueError(
				"Duplicate card details are missing. Run the duplicate "
				"check again before processing."
			)
		kept_rank = duplicate["kept_rank"]
		kept_cards = [
			card for card in cards if card["rank_name"] == kept_rank
		]
		if not kept_cards:
			raise ValueError(
				f"No card was found at the retained rank {kept_rank}."
			)
		keeper = min(
			enumerate(kept_cards),
			key=lambda item: (
				item[1]["position"]
				if isinstance(item[1]["position"], (int, float))
				else math.inf,
				item[0],
			),
		)[1]
		for card in cards:
			if card["card_id"] == keeper["card_id"]:
				continue
			if not card.get("short_url"):
				raise ValueError(
					f"The Trello link is missing for card {card['name']}."
				)
			plan.append(
				{
					"duplicate": card,
					"keeper": keeper,
					"username": duplicate["username"],
				}
			)
	return plan


def process_duplicate_cards(
	plan, api_token, progress_callback=None
):
	if not api_token:
		raise ValueError("A Trello API token is required.")
	if not plan:
		return 0

	cards_by_id = {}
	for item in plan:
		for card in (item["duplicate"], item["keeper"]):
			cards_by_id[card["card_id"]] = card

	for checked, card in enumerate(cards_by_id.values(), start=1):
		current = _trello_api_request(
			"GET",
			f"cards/{card['card_id']}",
			{"fields": "id,name,closed,idList"},
			api_token,
		)
		mismatches = []
		if current.get("closed") is not False:
			mismatches.append("card is closed or its status is unavailable")
		current_name = current.get("name")
		if (
			not isinstance(current_name, str)
			or current_name.strip() != card["name"]
		):
			mismatches.append("card name differs")
		if current.get("idList") != card["list_id"]:
			mismatches.append("card list differs")
		if mismatches:
			raise RuntimeError(
				f"Preflight could not verify Trello card "
				f"{card['name']!r} ({card['short_url']}): "
				+ ", ".join(mismatches)
				+ ". No cards were modified; run the check again."
			)
		if progress_callback is not None:
			progress_callback(
				f"Verified {checked} of {len(cards_by_id)} Trello cards."
			)

	for completed, item in enumerate(plan, start=1):
		duplicate = item["duplicate"]
		keeper = item["keeper"]
		_trello_api_request(
			"POST",
			f"cards/{duplicate['card_id']}/actions/comments",
			{"text": "duplicate"},
			api_token,
		)
		_trello_api_request(
			"PUT",
			f"cards/{duplicate['card_id']}",
			{"dueComplete": "true"},
			api_token,
		)
		_trello_api_request(
			"PUT",
			f"cards/{duplicate['card_id']}",
			{"closed": "true"},
			api_token,
		)
		_trello_api_request(
			"POST",
			f"cards/{keeper['card_id']}/actions/comments",
			{
				"text": (
					f"Archived duplicate card: {duplicate['name']} "
					f"{duplicate['short_url']}"
				)
			},
			api_token,
		)
		if progress_callback is not None:
			progress_callback(
				f"Processed {completed} of {len(plan)} duplicate cards."
			)
	return len(plan)


def check_citizenship_duplicates(
	progress_callback=None, api_token=None
):
	trello_cards_by_rank = _get_approved_trello_users(
		progress_callback, api_token
	)
	_, trello_duplicates = _deduplicate_trello_users(
		trello_cards_by_rank, {}
	)
	return {
		"board_url": TRELLO_BOARD_URL,
		"group_id": ROBLOX_GROUP_ID,
		"comparison_type": "duplicates_only",
		"selected_ranks": [],
		"ranks": [],
		"trello_duplicates": trello_duplicates,
	}


def compare_citizenship_rosters(
	progress_callback=None, selected_ranks=None, api_token=None
):
	if selected_ranks is None:
		selected_rank_keys = {rank.casefold() for rank in APPROVED_RANKS}
	else:
		selected_rank_keys = {
			rank.strip().casefold() for rank in selected_ranks
		}
	unknown_ranks = selected_rank_keys - {
		rank.casefold() for rank in APPROVED_RANKS
	}
	if unknown_ranks:
		raise ValueError(
			"Unknown citizenship rank(s): "
			+ ", ".join(sorted(unknown_ranks))
		)
	if not selected_rank_keys:
		raise ValueError("Select at least one citizenship rank.")

	trello_cards_by_rank = _get_approved_trello_users(
		progress_callback, api_token
	)
	roblox_roles = _get_roblox_roles(progress_callback)
	if progress_callback is not None:
		progress_callback("Loaded Roman Empire group ranks.")
	roblox_users_by_rank = {}
	role_by_rank = {}
	roblox_rank_by_user_id = {}
	roblox_rank_by_username = {}
	usernames_by_id = {}

	for rank_name in APPROVED_RANKS:
		role = roblox_roles.get(rank_name.casefold())
		if role is None:
			raise ValueError(
				f"The Roman Empire Roblox group has no {rank_name} rank."
			)
		role_by_rank[rank_name] = role
		role_users = _get_roblox_users(
			role["id"], rank_name, progress_callback
		)
		roblox_users_by_rank[rank_name] = {}
		for user in role_users.values():
			user_id = _normalise_user_id(user["user_id"])
			identity_key = (
				f"id:{user_id}"
				if user_id is not None
				else f"name:{user['username'].casefold()}"
			)
			roblox_users_by_rank[rank_name][identity_key] = user
			if user_id is not None:
				usernames_by_id[user_id] = user["username"]
				roblox_rank_by_user_id.setdefault(
					user_id, set()
				).add(role["name"])
			else:
				roblox_rank_by_username.setdefault(
					user["username"].casefold(), set()
				).add(role["name"])

	linked_user_ids = {
		user_id
		for cards in trello_cards_by_rank.values()
		for card in cards
		if (user_id := _normalise_user_id(card["user_id"])) is not None
	}
	unmatched_linked_user_ids = sorted(
		linked_user_ids - set(usernames_by_id)
	)
	linked_user_details = _get_unmatched_linked_user_details(
		unmatched_linked_user_ids, progress_callback
	)
	for user_id, details in linked_user_details.items():
		if details["username"]:
			usernames_by_id[user_id] = details["username"]
		if details["role_name"]:
			roblox_rank_by_user_id.setdefault(user_id, set()).add(
				details["role_name"]
			)

	trello_users_by_rank, trello_duplicates = _deduplicate_trello_users(
		trello_cards_by_rank, usernames_by_id
	)
	trello_rank_by_user_id = {}
	trello_rank_by_username = {}
	trello_user_by_id = {}
	trello_user_by_username = {}
	for rank_name, users in trello_users_by_rank.items():
		for user in users:
			user_id = user["user_id"]
			if user_id is not None:
				trello_rank_by_user_id.setdefault(
					user_id, set()
				).add(rank_name)
				trello_user_by_id[user_id] = user
			else:
				username_key = user["username"].casefold()
				trello_rank_by_username.setdefault(
					username_key, set()
				).add(rank_name)
				trello_user_by_username[username_key] = user

	comparison_ranks = []
	for rank_name in APPROVED_RANKS:
		if rank_name.casefold() not in selected_rank_keys:
			continue
		role = role_by_rank[rank_name]
		roblox_users = roblox_users_by_rank[rank_name]
		trello_users = trello_users_by_rank[rank_name]
		trello_users_by_identity = {
			(
				f"id:{user['user_id']}"
				if user["user_id"] is not None
				else f"name:{user['username'].casefold()}"
			): user
			for user in trello_users
		}
		trello_only = []
		for identity_key, user in trello_users_by_identity.items():
			if identity_key in roblox_users:
				continue
			other_roles = (
				roblox_rank_by_user_id.get(user["user_id"], set())
				if user["user_id"] is not None
				else roblox_rank_by_username.get(
					user["username"].casefold(), set()
				)
			)
			trello_only.append(
				{
					"username": user["username"],
					"trello_username": user["trello_username"],
					"found_in_rank": ", ".join(
						sorted(
							other_roles - {role["name"]},
							key=str.casefold,
						)
					) or None,
				}
			)

		roblox_only = []
		for identity_key, user in roblox_users.items():
			if identity_key in trello_users_by_identity:
				continue
			user_id = _normalise_user_id(user["user_id"])
			other_trello_ranks = (
				trello_rank_by_user_id.get(user_id, set())
				if user_id is not None
				else trello_rank_by_username.get(
					user["username"].casefold(), set()
				)
			)
			trello_match = (
				trello_user_by_id.get(user_id)
				if user_id is not None
				else trello_user_by_username.get(
					user["username"].casefold()
				)
			)
			roblox_only.append(
				{
					"username": user["username"],
					"trello_username": (
						trello_match["trello_username"]
						or trello_match["username"]
						if trello_match is not None
						else None
					),
					"found_in_rank": ", ".join(
						sorted(
							other_trello_ranks - {rank_name},
							key=str.casefold,
						)
					) or None,
				}
			)

		comparison_ranks.append(
			{
				"role_name": role["name"],
				"role_rank": role["rank"],
				"trello_count": len(trello_users),
				"roblox_count": len(roblox_users),
				"trello_only": sorted(
					trello_only,
					key=lambda item: item["username"].casefold(),
				),
				"roblox_only": sorted(
					roblox_only,
					key=lambda item: item["username"].casefold(),
				),
			}
		)

	return {
		"board_url": TRELLO_BOARD_URL,
		"group_id": ROBLOX_GROUP_ID,
		"comparison_type": "comparison",
		"selected_ranks": [
			rank
			for rank in APPROVED_RANKS
			if rank.casefold() in selected_rank_keys
		],
		"ranks": comparison_ranks,
		"trello_duplicates": trello_duplicates,
	}
