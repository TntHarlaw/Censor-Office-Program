import json
import re
import time
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import Request, urlopen


BOARD_ID = "Lk3S0fRc"
BOARD_URL = "https://trello.com/b/Lk3S0fRc/rome-directorate-civilis"
APPROVED_LISTS = (
	("Gens", "Approved Gentes"),
	("Colleges", "Approved Colleges"),
	("Organizations", "Approved Organizations"),
)
SECTION_CARDS = {
	"Gens": {
		"imperial gentes",
		"patrician gentes",
		"equestrian gentes",
		"plebeian gentes",
	},
	"Colleges": {"state colleges", "public colleges"},
	"Organizations": {
		"news organizations",
		"province",
		"entertainment & other",
		"law firms",
	},
}
RUNNER_LABELS = {
	"run by",
	"pater",
	"mater",
	"curator",
	"procurator",
	"president",
	"deputy president",
	"patron of the order",
	"deputy of the order",
	"curator of the order",
	"founder",
	"owner",
	"leader",
	"director",
	"governor",
	"head",
}
URL_PATTERN = re.compile(r"https?://[^\s<>\])]+", re.IGNORECASE)


def get_json(url):
	request = Request(
		url,
		headers={"User-Agent": "CensorDirectorateGroups/1.0"},
	)
	for attempt in range(5):
		try:
			with urlopen(request, timeout=30) as response:
				return json.load(response)
		except HTTPError as error:
			if error.code != 429 or attempt == 4:
				raise
			try:
				delay = float(error.headers.get("Retry-After", ""))
			except (TypeError, ValueError):
				delay = 2 ** attempt
			time.sleep(max(0, min(delay, 30)))


def _is_section_card(category, name):
	normalized = name.strip().casefold()
	if not normalized or set(normalized) == {"-"}:
		return True
	if normalized.startswith("[approved ") and normalized.endswith("]"):
		return True
	return normalized in SECTION_CARDS[category]


def _clean_runner(value):
	value = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", value)
	value = re.sub(r"[*_`~]", "", value)
	value = re.sub(r"\s+", " ", value).strip()
	if value.casefold() in {"", "n/a", "na", "(name)", "name"}:
		return None
	return value


def _get_runners(description):
	runners = []
	for line in description.splitlines():
		line = re.sub(r"^\s*>+\s*", "", line)
		line = re.sub(r"^\s*[-+]\s*", "", line)
		line = re.sub(r"[*_`~]", "", line).strip()
		match = re.match(r"^([^:]{1,80})\s*:\s*(.*)$", line)
		if match is None:
			continue
		label, value = match.groups()
		if re.sub(r"\s+", " ", label.casefold()).strip() not in RUNNER_LABELS:
			continue
		runners.append(f"{label.strip()}: {_clean_runner(value) or 'N/A'}")
	return "; ".join(runners) or "N/A"


def _get_link_flags(description, attachments=()):
	has_discord = False
	has_roblox_group = False
	urls = [
		match.group(0).rstrip(".,;:!?")
		for match in URL_PATTERN.finditer(description)
	]
	urls.extend(
		attachment.get("url", "")
		for attachment in attachments
		if isinstance(attachment.get("url"), str)
	)
	for url in urls:
		parsed = urlsplit(url)
		host = (parsed.hostname or "").casefold()
		if host.startswith("www."):
			host = host[4:]
		path = parsed.path.casefold()
		if (
			host == "discord.gg"
			or (
				host in {"discord.com", "discordapp.com"}
				and (
					path.startswith("/invite/")
					or path.startswith("/servers/")
				)
			)
		):
			has_discord = True
		if (
			(host == "roblox.com" or host.endswith(".roblox.com"))
			and re.match(r"^/(?:communities|groups)/\d+(?:/|$)", path)
		):
			has_roblox_group = True
	return has_discord, has_roblox_group


def _get_approved_cards(category, list_id, progress_callback):
	params = urlencode(
		{
			"filter": "open",
			"fields": "name,desc",
			"attachments": "true",
			"attachment_fields": "url",
		}
	)
	cards = get_json(
		f"https://api.trello.com/1/lists/{list_id}/cards?{params}"
	)
	if not isinstance(cards, list):
		raise ValueError(f"Trello returned invalid cards for {category}.")

	groups = []
	for card in cards:
		name = (card.get("name") or "").strip()
		description = card.get("desc") or ""
		if _is_section_card(category, name):
			continue
		has_discord, has_roblox_group = _get_link_flags(
			description, card.get("attachments") or ()
		)
		groups.append(
			{
				"category": category,
				"group_name": name or "N/A",
				"runners": _get_runners(description),
				"has_discord": has_discord,
				"has_roblox_group": has_roblox_group,
			}
		)
	if progress_callback is not None:
		progress_callback(f"Loaded {len(groups)} approved {category.lower()}.")
	return groups


def load_directorate_groups(progress_callback=None):
	lists = get_json(
		f"https://api.trello.com/1/boards/{BOARD_ID}/lists?"
		"filter=open&fields=id,name,closed"
	)
	if not isinstance(lists, list):
		raise ValueError("Trello returned an invalid board list response.")

	lists_by_name = {
		(item.get("name") or "").strip().casefold(): item
		for item in lists
		if not item.get("closed")
	}
	groups = []
	for category, list_name in APPROVED_LISTS:
		trello_list = lists_by_name.get(list_name.casefold())
		if trello_list is None:
			raise ValueError(f"Trello list was not found: {list_name}")
		if progress_callback is not None:
			progress_callback(f"Loading {list_name}...")
		groups.extend(
			_get_approved_cards(
				category, trello_list["id"], progress_callback
			)
		)
	return {"board_url": BOARD_URL, "groups": groups}
