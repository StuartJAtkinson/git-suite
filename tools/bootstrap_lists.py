#!/usr/bin/env python3
"""
bootstrap_lists.py — declarative sync for the 28 GitHub User Lists matching
TAXONOMY.md (2026-12-06 full Rung 1–6 walk: 70 owned + 737 starred repos).

Idempotent and paginated:
- Existing Lists with the same name are reused (and descriptions kept in sync).
- List items are paginated past 100 (`items(first: 100, after: $cursor)`) so
  large lists (e.g. `Ai — Agent Tooling`) never drop members above item #100.
- Repository node IDs are resolved in GraphQL batches of 40 aliases.
- `updateUserListsForItem` is called only for repositories whose list set
  actually changed, preserving any unmanaged User Lists.

Credential flow (LLM never sees raw tokens):
  1. GITHUB_LISTS_TOKEN env var (preferred — `infisical run` or `gh auth token`).
  2. INFISICAL_TOKEN env var → fetch INFISICAL_SECRET_NAME from Infisical.

No new dependencies — stdlib only (`http.client`, `urllib.request`, `json`, `os`).
"""
from __future__ import annotations

import http.client
import json
import os
import sys
import time
import urllib.error
import urllib.request
from typing import Any

GQL_CREATE_LIST = """
mutation CreateUserList($name: String!, $description: String!, $isPrivate: Boolean!) {
  createUserList(input: {name: $name, description: $description, isPrivate: $isPrivate}) {
    list { id name slug description isPrivate }
  }
}
""".strip()

GQL_ALL_LISTS = """
query AllLists {
  viewer {
    lists(first: 100) {
      totalCount
      nodes {
        id
        name
        slug
        description
        isPrivate
      }
    }
  }
}
""".strip()

GQL_LIST_ITEMS_PAGE = """
query ListItemsPage($listId: ID!, $cursor: String) {
  node(id: $listId) {
    ... on UserList {
      items(first: 100, after: $cursor) {
        pageInfo { hasNextPage endCursor }
        nodes {
          ... on Repository { id }
        }
      }
    }
  }
}
""".strip()

GQL_REPO_ID = """
query RepoId($owner: String!, $name: String!) {
  repository(owner: $owner, name: $name) {
    id
    nameWithOwner
  }
}
""".strip()

GQL_UPDATE_LIST = """
mutation UpdateUserList($listId: ID!, $description: String!) {
  updateUserList(input: {listId: $listId, description: $description}) {
    list { id name }
  }
}
""".strip()

GQL_UPDATE_LISTS = """
mutation UpdateListsForItem($itemId: ID!, $listIds: [ID!]!) {
  updateUserListsForItem(input: {itemId: $itemId, listIds: $listIds}) {
    item {
      ... on Repository { id nameWithOwner }
    }
  }
}
""".strip()

USER_AGENT = "git-suite-bootstrap-lists/2.0"


def _redact_msg(msg: str) -> str:
    for needle in ("Bearer ", "bearer ", "token="):
        if needle in msg.lower():
            return "[redacted — token-bearing error]"
    return msg


def _post_json(url: str, headers: dict[str, str], body: bytes, timeout: int) -> bytes:
    """POST JSON; raise on non-2xx with redacted body."""
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        msg = _redact_msg(exc.read().decode(errors="replace"))
        raise RuntimeError(f"POST {url} → HTTP {exc.code}: {msg}")


class _GitHubGQLSession:
    """Keep-alive HTTPS session for serial GraphQL queries and mutations."""

    def __init__(self, token: str) -> None:
        self._token = token
        self._conn: http.client.HTTPSConnection | None = None

    def _connect(self) -> http.client.HTTPSConnection:
        if self._conn is None:
            self._conn = http.client.HTTPSConnection("api.github.com", timeout=60)
        return self._conn

    def call(
        self,
        query: str,
        variables: dict[str, Any],
        *,
        allow_not_found: bool = False,
    ) -> dict[str, Any]:
        payload = json.dumps({"query": query, "variables": variables}).encode()
        headers = {
            "Authorization": f"Bearer {self._token}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
        }
        for attempt in range(3):
            conn = self._connect()
            try:
                conn.request("POST", "/graphql", body=payload, headers=headers)
                resp = conn.getresponse()
                raw = resp.read()
                if resp.status in (502, 503, 504) and attempt < 2:
                    self._conn = None
                    time.sleep(1)
                    continue
                if resp.status >= 400:
                    raise RuntimeError(
                        f"POST https://api.github.com/graphql → HTTP {resp.status}: "
                        f"{_redact_msg(raw.decode(errors='replace'))}"
                    )
                break
            except (http.client.HTTPException, OSError):
                self._conn = None
                if attempt == 2:
                    raise
        data = json.loads(raw)
        errors = data.get("errors") or []
        if errors:
            if allow_not_found and all(e.get("type") == "NOT_FOUND" for e in errors):
                return data.get("data") or {}
            raise RuntimeError(f"GraphQL errors: {errors}")
        return data["data"]


def fetch_github_token_from_infisical() -> str:
    """Resolve the GitHub PAT from env / Infisical. Returns the token; never logs it."""
    direct = os.environ.get("GITHUB_LISTS_TOKEN")
    if direct:
        return direct.strip()

    infisical_token = os.environ.get("INFISICAL_TOKEN")
    if not infisical_token:
        sys.exit(
            "No GITHUB_LISTS_TOKEN or INFISICAL_TOKEN env var.\n\n"
            "  Recommended — Infisical CLI:\n"
            "    infisical init --domain https://infisical.stuartjatkinson.co.uk\n"
            "    infisical run --env=dev --path=/ -- python bootstrap_lists.py\n\n"
            "  Or directly:\n"
            "    $env:GITHUB_LISTS_TOKEN = (gh auth token); python tools/bootstrap_lists.py\n"
        )

    host = os.environ.get("INFISICAL_HOST", "https://infisical.stuartjatkinson.co.uk").rstrip("/")
    secret_name = os.environ.get("INFISICAL_SECRET_NAME", "GITHUB_LISTS_TOKEN")
    api_version = os.environ.get("INFISICAL_API_VERSION", "v3")

    url = f"{host}/api/{api_version}/secrets/raw/{secret_name}"
    raw_bytes = _post_json(
        url,
        {
            "Authorization": f"Bearer {infisical_token}",
            "Content-Type": "application/json",
            "User-Agent": USER_AGENT,
        },
        b"{}",
        timeout=30,
    )
    data = json.loads(raw_bytes)
    secret_value = (
        data.get("secret", {}).get("secretValue")
        if isinstance(data.get("secret"), dict)
        else None
    ) or data.get("secretValue")
    if not secret_value:
        sys.exit(f"Infisical response missing secretValue for {secret_name}: keys={list(data)}")
    return secret_value


def fetch_existing_lists(gql: _GitHubGQLSession) -> dict[str, dict[str, Any]]:
    """Fetch viewer list metadata, then paginate `items(first: 100)` per list.

    Splitting items out of `GQL_ALL_LISTS` avoids GitHub's 10,000-node nested
    GraphQL timeout (`502 Bad Gateway`) once 25+ lists hold hundreds of repos.
    """
    data = gql.call(GQL_ALL_LISTS, {})
    out: dict[str, dict[str, Any]] = {}
    for node in data["viewer"]["lists"]["nodes"]:
        all_nodes: list[dict[str, Any]] = []
        cursor: str | None = None
        while True:
            page = gql.call(GQL_LIST_ITEMS_PAGE, {"listId": node["id"], "cursor": cursor})
            ul_items = ((page.get("node") or {}).get("items")) or {}
            all_nodes.extend(ul_items.get("nodes") or [])
            page_info = ul_items.get("pageInfo") or {}
            if not (page_info.get("hasNextPage") and page_info.get("endCursor")):
                break
            cursor = page_info["endCursor"]
        node["items"] = {"nodes": all_nodes}
        out[node["name"]] = node
    return out


def build_batch_repo_query(batch: list[str]) -> tuple[str, dict[str, str]]:
    """Build an aliased GraphQL query resolving up to N `owner/name` slugs at once."""
    var_defs: list[str] = []
    fields: list[str] = []
    variables: dict[str, str] = {}
    for idx, slug in enumerate(batch):
        owner, name = ("StuartJAtkinson", slug) if "/" not in slug else slug.split("/", 1)
        var_defs.append(f"$o{idx}: String!, $n{idx}: String!")
        fields.append(f"r{idx}: repository(owner: $o{idx}, name: $n{idx}) {{ id nameWithOwner }}")
        variables[f"o{idx}"] = owner
        variables[f"n{idx}"] = name
    query = f"query BatchRepos({', '.join(var_defs)}) {{\n  " + "\n  ".join(fields) + "\n}"
    return query, variables


def resolve_repo_ids(
    slugs: list[str],
    gql: _GitHubGQLSession,
    batch_size: int = 40,
) -> dict[str, tuple[str, str] | None]:
    """Resolve `slug -> (node_id, nameWithOwner) | None` in batches."""
    unique = sorted(set(slugs))
    resolved: dict[str, tuple[str, str] | None] = {}
    for start in range(0, len(unique), batch_size):
        chunk = unique[start : start + batch_size]
        query, variables = build_batch_repo_query(chunk)
        data = gql.call(query, variables, allow_not_found=True)
        for idx, slug in enumerate(chunk):
            repo = data.get(f"r{idx}")
            resolved[slug] = (repo["id"], repo["nameWithOwner"]) if repo else None
    return resolved


def compute_membership_mutations(
    existing_item_lists: dict[str, set[str]],
    desired_managed_lists: dict[str, set[str]],
    managed_list_ids: set[str],
) -> list[tuple[str, list[str]]]:
    """Return `(item_id, sorted_final_list_ids)` only for items whose list set changed.

    Preserves memberships on any User List outside `managed_list_ids`, while
    adding new memberships and pruning stale ones across managed lists.
    """
    mutations: list[tuple[str, list[str]]] = []
    all_item_ids = sorted(set(existing_item_lists) | set(desired_managed_lists))
    for item_id in all_item_ids:
        current = existing_item_lists.get(item_id, set())
        unmanaged = current - managed_list_ids
        target = unmanaged | desired_managed_lists.get(item_id, set())
        if target != current:
            mutations.append((item_id, sorted(target)))
    return mutations


# Aspirational roadmap entries — not on GitHub yet, retried on each run.
ASPIRATIONAL: set[str] = {
    "StuartJAtkinson/sql_schema_visualizer",
    "StuartJAtkinson/homelab-mcp",
    "StuartJAtkinson/ask-ai",
    "StuartJAtkinson/stardog",
    "StuartJAtkinson/sparql.anything",
    "StuartJAtkinson/chemeter-data",
    "StuartJAtkinson/democracy-watcher",
    "StuartJAtkinson/aw-watcher-netstatus",
    "StuartJAtkinson/aw-watcher-media-player",
    "StuartJAtkinson/timeliner",
}

LISTS: list[dict[str, Any]] = [
    {
        "name": "Operating Systems & Desktop",
        "description": "Rung 1 / Single Computer: OS tweaks, compat layers, single-box utilities, and domain-agnostic file/object storage.",
        "members": [
            "ChrisTitusTech/linutil",
            "ChrisTitusTech/winutil",
            "CursorTouch/Windows-MCP",
            "felixrieseberg/windows95",
            "HeyPuter/puter",
            "itsmattkc/dotnet9x",
            "iyaja/llama-fs",
            "johnjago/awesome-free-software",
            "LaurieWired/tailslayer",
            "minio/minio",
            "MishanPoudel/Windows11-3.0",
            "netbootxyz/netboot.xyz",
            "nextcloud/all-in-one",
            "nextcloud/desktop",
            "notepad-plus-plus/notepad-plus-plus",
            "opengapps/opengapps",
            "perk11/runwhenidle",
            "sb-ocr/3d-printed-nas",
            "TagStudioDev/TagStudio",
            "valnoxy/GoAwayEdge",
            "vladikoff/chromeos-apk"
        ]
    },
    {
        "name": "Database",
        "description": "Rung 1 / Single Computer: storage engines and generic DB tooling. Ordered within: relational → multi-model → graph. Discriminator 4 (engine vs dataset) — software that knows what its data means lives here, not Storage.",
        "members": [
            "StuartJAtkinson/sql-schema-miner",
            "StuartJAtkinson/sql_schema_visualizer",
            "arangodb/arangodb",
            "bytebase/bytebase",
            "catalinmiron/awesome-prisma",
            "circuithub/rel8",
            "dbeaver/cloudbeaver",
            "eisman/neo4jd3",
            "jbmusso/awesome-graph",
            "lyqht/awesome-supabase",
            "mabel-dev/opteryx",
            "marqo-ai/marqo",
            "memgraph/ai-demos",
            "neo4j-contrib/neomodel",
            "neo4j/neo4j",
            "neueda/awesome-neo4j",
            "nocodb/nocodb",
            "schemacrawler/SchemaCrawler",
            "shevekk/QueryGraph",
            "sqlhabit/sql_schema_visualizer",
            "supabase/supabase"
        ]
    },
    {
        "name": "Networking, Auth & Remote Access",
        "description": "Rung 2 / Access: VPN/mesh overlays, DNS, reverse proxies, SSO/IAM/secrets, and remote session transport (RDP/VNC/IP-KVM).",
        "members": [
            "11notes/docker-netbird",
            "authelia/authelia",
            "buildwithparallel/crosstalk",
            "cisco-open/network-sketcher",
            "fabriziosalmi/certmate",
            "Infisical/infisical",
            "ivpn/desktop-app",
            "jetkvm/kvm",
            "juanfont/headscale",
            "kdeldycke/awesome-iam",
            "keycloak/keycloak",
            "m1k1o/neko",
            "mRemoteNG/mRemoteNG",
            "NLnetLabs/unbound",
            "openziti/zrok",
            "passteque/gluetun",
            "redecentralize/alternative-internet",
            "ResiBridge/mkdocs-openapi",
            "tailscale/tailscale",
            "TigerVNC/tigervnc",
            "tobychui/zoraxy",
            "traefik/traefik"
        ]
    },
    {
        "name": "Observability & Security",
        "description": "Rung 3 / Observability & Security: metrics, uptime, SRE incident response, vulnerability scanning, and packet analysis.",
        "members": [
            "gnacho/netpulse",
            "HolmesGPT/holmesgpt",
            "louislam/uptime-kuma",
            "MayankPandey01/Jira-Lens",
            "monitoringartist/zabbix-docker-monitoring",
            "netdata/netdata",
            "nicolargo/glances",
            "rcourtman/Pulse",
            "secdev/awesome-scapy",
            "trimstray/the-book-of-secret-knowledge",
            "WFPIII/opnsense-observatory"
        ]
    },
    {
        "name": "Homelab",
        "description": "Substrate of the homelab — hypervisors, orchestration, IaC, container lifecycle, and self-hosted dashboards. The leaf that turns one box into many. Q-anchor: server / Q58326 (Wikidata).",
        "members": [
            "StuartJAtkinson/homelab-designer",
            "StuartJAtkinson/homelab-mcp",
            "awesome-selfhosted/awesome-selfhosted",
            "beclab/Olares",
            "bjeans/homelab-mcp",
            "causefx/Organizr",
            "community-scripts/ProxmoxVE",
            "containrrr/watchtower",
            "Corsinvest/awesome-proxmox-ve",
            "cozystack/cozystack",
            "crowbar/crowbar",
            "fabriziosalmi/proxmox-lxc-autoscale",
            "fabriziosalmi/proxmox-vm-autoscale",
            "gethomepage/homepage",
            "glanceapp/glance",
            "Higangssh/homebutler",
            "homer-dashboard/homer",
            "iib0011/omni-tools",
            "khuedoan/homelab",
            "linuxserver/Heimdall",
            "LombardiDaniel/swarm-ansible",
            "louislam/dockge",
            "mirceanton/home-ops",
            "moghtech/komodo",
            "mortennordbye/homelab",
            "openstack/openstack",
            "Peco602/ansible-linux-docker",
            "podman-container-tools/podman",
            "portainer/portainer",
            "Pouzor/homelable",
            "rancher/rancher",
            "semaphoreui/semaphore",
            "SimpleHomelab/Deployrr",
            "veggiemonk/awesome-docker"
        ]
    },
    {
        "name": "IT Support & Device Mgmt",
        "description": "Work ticketing, end-user IT, and per-device tooling — help-desk, install, configure, repair, find, led by guided-tickets.",
        "members": [
            "StuartJAtkinson/EMailParseAI",
            "StuartJAtkinson/guided-tickets",
            "atlassian-api/atlassian-python-api",
            "awesome-foss/awesome-sysadmin",
            "dbeley/gsmarena-scraper",
            "Devolutions/UniGetUI",
            "docyx/pc-part-dataset",
            "garethflowers/nodejs-portable",
            "Genymobile/scrcpy",
            "lj-sec/Install-Git",
            "MaryOstovar/GSMarena-crawl",
            "MayankPandey01/Jira-Lens",
            "nordmarin/gsmarena-api",
            "pawelrychlik/jira-dependency-graph",
            "pycontribs/jira",
            "RedPlanetHQ/tegon",
            "ryanoasis/nerd-fonts",
            "seemoo-lab/openhaystack",
            "sheabunge/GitPortable"
        ]
    },
    {
        "name": "Home Automation",
        "description": "Smart-home orchestration, Home Assistant SVG floorplans, room presence, and appliance/energy automation, led by smarthome-ecovax.",
        "members": [
            "StuartJAtkinson/smarthome-ecovax",
            "davidcoulson/home-presence-guide",
            "davidusb-geek/emhass",
            "ExperienceLovelace/ha-floorplan",
            "hacs/integration",
            "phrz/lg-washer-dryer-card",
            "shmuelzon/home-assistant-floor-plan"
        ]
    },
    {
        "name": "Ingestion",
        "description": "Rung 6 / Data Input: pull external streams (social, footprint, calendar, email, documents, audio, web) into local repositories for facet splitting and presentation.",
        "members": [
            "StuartJAtkinson/discord-transcriber",
            "StuartJAtkinson/dnd-session-recorder",
            "StuartJAtkinson/EMailParseAI",
            "StuartJAtkinson/FreshView",
            "StuartJAtkinson/headless-recorder",
            "StuartJAtkinson/multitudes",
            "StuartJAtkinson/playwright-tampermonkey-mcp",
            "StuartJAtkinson/portia",
            "StuartJAtkinson/socialMediaArchiver",
            "StuartJAtkinson/STTScrape",
            "StuartJAtkinson/YouTubeExtension",
            "ActivityWatch/aw-import-ical",
            "airbytehq/airbyte",
            "aisingapore/TagUI",
            "alabarga/linkedin-api",
            "apify/apify-sdk-python",
            "apify/crawlee",
            "apify/crawlee-python",
            "AppFlowy-IO/AppFlowy",
            "batmanscode/Talk2Book",
            "checkly/headless-recorder",
            "christian-bromann/awesome-selenium",
            "cjmach/pstconv",
            "clopso/tweetext",
            "crawlbase/crawlbase-python",
            "danmactough/node-feedparser",
            "datalab-to/marker",
            "docling-project/docling",
            "element-hq/synapse",
            "fabriziosalmi/UglyFeed",
            "gitroomhq/postiz-app",
            "huginn/huginn",
            "jamesturk/scrapeghost",
            "jazware/bsky-experiments",
            "joelsaupe/html-tree-generator__chrome-extension",
            "JustAnotherArchivist/snscrape",
            "karakeep-app/karakeep",
            "ksanjeev284/reddit-universal-scraper",
            "lalitpagaria/reddit-rss-reader",
            "Mandrenkov/FreshView",
            "marcomaroni-github/twitter-to-bluesky",
            "mastodon/mastodon",
            "microsoft/playwright",
            "miniflux/v2",
            "obsei/obsei",
            "omniliberaldeletes/deletesbot",
            "Pulover/PuloversMacroCreator",
            "Ruud14/Page-Manipulator",
            "ScrapeGraphAI/Scrapegraph-ai",
            "ScrapingAnt/scrapingant-client-python",
            "ScrapingBee/scrapingbee-python",
            "scrapinghub/portia",
            "seandearnaley/reddit-gpt-summarizer",
            "spider-rs/spider",
            "super-productivity/super-productivity",
            "taspinar/twitterscraper",
            "TheGreatBonnie/aipoweredpowerpointapp",
            "timhutton/twitter-archive-parser",
            "unclecode/crawl4ai",
            "veekaybee/blusky",
            "webis-de/webis-tldr-17-corpus"
        ]
    },
    {
        "name": "Code & Build Tooling",
        "description": "Developer productivity, portfolio consolidation, code navigation, bulk repo tooling, and CS curricula, led by git-suite.",
        "members": [
            "StuartJAtkinson/bloop",
            "StuartJAtkinson/git-suite",
            "StuartJAtkinson/UsefulCodeToMakeGists",
            "acaudwell/Gource",
            "agamm/awesome-developer-first",
            "aknip/Coding-Cheatsheets",
            "asottile/all-repos",
            "astralapp/astral",
            "basharovV/StumbleUponAwesome",
            "BloopAI/bloop",
            "ByteByteGoHq/system-design-101",
            "chanhx/crabviz",
            "codeaprendiz/learn-devops",
            "codecrafters-io/build-your-own-x",
            "coderstats/cxt_coderstats",
            "codesandbox/codesandbox-client",
            "cschlosser/doxdocgen",
            "EbookFoundation/free-programming-books",
            "electron/electron",
            "fabriziosalmi/repos",
            "freeCodeCamp/freeCodeCamp",
            "garethflowers/vscode-portable",
            "Graphify-Labs/graphify",
            "Helixform/CodeCursor",
            "infracost/infracost",
            "jenkinsci/jenkins",
            "joho/awesome-code-review",
            "lark-parser/lark",
            "league1991/CodeAtlasVsix",
            "mhxion/awesome-discord-communities",
            "mislavcimpersak/awesome-dev-fun",
            "nevalang/neva",
            "nilbuild/developer-roadmap",
            "ripienaar/free-for-dev",
            "romkatv/powerlevel10k",
            "seladb/StarTrack-js",
            "sindresorhus/awesome",
            "sindresorhus/awesome-electron",
            "skeeto/w64devkit",
            "steveloughran/winutils",
            "trackawesomelist/trackawesomelist",
            "vblagoje/reno-auto",
            "wezterm/wezterm",
            "xpipe-io/xpipe",
            "zachflower/awesome-open-source-supporters"
        ]
    },
    {
        "name": "Data Vis & Web/API",
        "description": "Rung 5 / Data Systems & Web: diagramming, charting, graph layouts, BI apps, API gateways, OpenAPI/GraphQL, and web UI.",
        "members": [
            "StuartJAtkinson/venn.js",
            "alyssaxuu/flowy",
            "animate-css/animate.css",
            "api-platform/api-platform",
            "apioo/fusio",
            "APIs-guru/awesome-openapi3",
            "APIs-guru/openapi-directory",
            "apollographql/apollo-client",
            "atlassian/react-beautiful-dnd",
            "aviaryan/awesome-no-login-web-apps",
            "AykutSarac/jsoncrack.com",
            "benfred/venn.js",
            "bhargavchippada/forceatlas2",
            "caddyserver/caddy",
            "chentsulin/awesome-graphql",
            "collective/awesome-plone",
            "d3/d3",
            "gradio-app/gradio",
            "hal9ai/awesome-dataviz",
            "icons8/flat-color-icons",
            "jacomyal/sigma.js",
            "jaykdoe/infranodus",
            "jerosoler/Drawflow",
            "jwagner/Neonflames",
            "Kikobeats/awesome-api",
            "Kong/kong",
            "lightdash/lightdash",
            "lucasjunqueira-var/tilbuci",
            "mermaid-js/mermaid",
            "microsoft/SandDance",
            "mingrammer/diagrams",
            "mjhea0/awesome-flask",
            "mrdoob/three.js",
            "n0shake/Public-APIs",
            "networkx/networkx",
            "NorthwoodsSoftware/GoJS",
            "openmhealth/web-visualizations",
            "peterrodgers/EulerAPE",
            "PratikSingh121/ResearchPlot",
            "public-apis/public-apis",
            "ravirupareliya/awesome-actions-on-google",
            "retejs/rete",
            "sergey-pimenov/awesome-web-animation",
            "sjfricke/awesome-webgl",
            "SortableJS/Sortable",
            "streamlit/roadmap",
            "streamlit/streamlit",
            "tctianchi/pyvenn",
            "TryGhost/Ghost",
            "wbkd/awesome-d3",
            "xyflow/xyflow"
        ]
    },
    {
        "name": "Ai — Agent Tooling",
        "description": "AI agent harnesses, MCP servers, RAG workflows, and personal ToK/BFO knowledge workspaces (Atelier-Harness + Atelier-Synthesis).",
        "members": [
            "StuartJAtkinson/ask-ai",
            "StuartJAtkinson/Atelier-Harness",
            "StuartJAtkinson/Atelier-Synthesis",
            "StuartJAtkinson/crewAI-examples",
            "StuartJAtkinson/Multi-agent-DataAnalysis",
            "agent0ai/agent-zero",
            "Aider-AI/aider",
            "aimug-org/austin_langchain",
            "appcypher/awesome-mcp-servers",
            "assafelovic/gpt-researcher",
            "AutoForgeAI/autoforge",
            "BasedHardware/omi",
            "BeehiveInnovations/pal-mcp-server",
            "BoundaryML/baml",
            "bragai/bRAG-langchain",
            "brenpoly/be-more-agent",
            "browser-use/browser-use",
            "browser-use/web-ui",
            "bytedance/UI-TARS-desktop",
            "Chainlit/chainlit",
            "Cinnamon/kotaemon",
            "cmooredev/RepoReader",
            "codestoryai/aide",
            "coleam00/Archon",
            "ComposioHQ/composio",
            "crewAIInc/crewAI",
            "crewAIInc/crewAI-examples",
            "CYQIQ/MultiCoT",
            "danielmiessler/Fabric",
            "danielmiessler/Substrate",
            "deepseek-ai/deepseek-harness",
            "deepset-ai/haystack",
            "deepset-ai/haystack-core-integrations",
            "developersdigest/llm-answer-engine",
            "digipulse-engineering/GAAI-framework",
            "docker/genai-stack",
            "Doriandarko/maestro",
            "e2b-dev/awesome-ai-agents",
            "earendil-works/pi",
            "f/prompts.chat",
            "flepied/second-brain-agent",
            "FlowiseAI/Flowise",
            "FoundationAgents/MetaGPT",
            "google-gemini/gemini-cli",
            "googleapis/gcloud-mcp",
            "greenfield-inc/Pane",
            "griptape-ai/griptape",
            "gustavz/DataChad",
            "hrithikkoduri/WebRover",
            "huggingface/llm-ls",
            "huggingface/llm-vscode",
            "hwchase17/langchain-hub",
            "illegalstudio/lazyagent",
            "infiniflow/ragflow",
            "InternLM/MindSearch",
            "kyrolabs/awesome-langchain",
            "LAION-AI/Open-Assistant",
            "langchain-ai/langchain",
            "langchain-ai/langchain-extract",
            "langchain-ai/langgraph",
            "langchain-ai/langserve",
            "langchain-ai/langsmith-cookbook",
            "langchain-ai/local-deep-researcher",
            "langchain-ai/rag-from-scratch",
            "langchain4j/langchain4j-examples",
            "langflow-ai/langflow",
            "lobehub/lobehub",
            "MadcowD/ell",
            "mattzcarey/shippie",
            "Maximilian-Winter/llama-cpp-agent",
            "mem0ai/mem0",
            "microsoft/TaskWeaver",
            "modelcontextprotocol/servers",
            "moorew/be-more-hailo",
            "mostalt/langgraph-search-agents",
            "n8n-io/n8n",
            "nerding-io/n8n-nodes-mcp",
            "neuml/txtai",
            "NirDiamant/RAG_Techniques",
            "node-red/node-red",
            "NousResearch/hermes-agent",
            "odysseus-dev/odysseus",
            "omnigent-ai/omnigent",
            "OpenBMB/XAgent",
            "opencx-labs/copilot",
            "OpenHands/OpenHands",
            "openinterpreter/openinterpreter",
            "Osly-AI/Pocket-Flow-Framework",
            "oso95/Codirigent",
            "OwlAIProject/Owl",
            "particlefuture/1mcpserver",
            "PipedreamHQ/pipedream",
            "refly-ai/refly",
            "restyler/awesome-n8n",
            "run-llama/llama_deploy",
            "run-llama/llama_index",
            "samwit/langchain-tutorials",
            "ShishirPatil/gorilla",
            "siddsachar/row-bot",
            "simbianai/taskgen",
            "sindresorhus/awesome-chatgpt",
            "strnad/CrewAI-Studio",
            "The-Vibe-Company/quivr",
            "thunlp/ProactiveAgent",
            "triggerdotdev/trigger.dev",
            "truera/trulens",
            "wowhops/crewai-factory-crew"
        ]
    },
    {
        "name": "AI — Models, ML & Serving",
        "description": "Local LLM inference/gateways (Ollama, LiteLLM), fine-tuning, NLP, embeddings, Text-to-SQL, and ML datasets.",
        "members": [
            "BerriAI/litellm",
            "data-prep-kit/data-prep-kit",
            "declare-lab/conv-emotion",
            "determined-ai/determined",
            "dgarnitz/vectorflow",
            "explosion/spaCy",
            "fastai/fastbook",
            "grai-io/grai-core",
            "huggingface/awesome-huggingface",
            "huggingface/datasets",
            "huggingface/sentence-transformers",
            "huggingface/tokenizers",
            "huggingface/transformers",
            "HumanSignal/label-studio",
            "iot-salzburg/gpu-jupyter",
            "janhq/jan",
            "jessevig/bertviz",
            "LargeWorldModel/LWM",
            "lutzroeder/netron",
            "m87-labs/moondream",
            "MaartenGr/BERTopic",
            "Mintplex-Labs/anything-llm",
            "mudler/LocalAI",
            "nltk/nltk",
            "nomic-ai/gpt4all",
            "ollama/ollama",
            "ollama/ollama-python",
            "open-webui/open-webui",
            "openfoundry-ai/model_manager",
            "piskvorky/gensim",
            "RasaHQ/rasa",
            "roboflow/maestro",
            "securefederatedai/openfederatedlearning",
            "sinaptik-ai/pandas-ai",
            "Vaibhavs10/fast-llm.rs",
            "vanna-ai/vanna",
            "YiVal/YiVal",
            "zylon-ai/private-gpt"
        ]
    },
    {
        "name": "3D, Vision & Photogrammetry",
        "description": "Computer vision, photo restoration, OCR, segmentation (SAM), photogrammetry, NeRF/Gaussian splatting, and 3D assets.",
        "members": [
            "StuartJAtkinson/AIPhotoRestore",
            "ageitgey/face_recognition",
            "allenai/objaverse-xl",
            "autonomousvision/sdfstudio",
            "awesome-NeRF/awesome-NeRF",
            "benrugg/AI-Render",
            "biometrics/openbr",
            "BoyBaykiller/Newtonian-Particle-Simulator",
            "cdcseacave/openMVS",
            "cvlab-columbia/zero123",
            "egtwobits/mesh_mesh_align_plus",
            "facebookresearch/pifuhd",
            "facebookresearch/segment-anything",
            "fofr/cog-face-to-many",
            "frtru/GemParticles",
            "google-research/multinerf",
            "Griperis/BlenderDataVis",
            "isl-org/Open3D",
            "manyfold3d/manyfold",
            "mohan-aditya05/text_analysis_ocr_service",
            "mrgloom/awesome-semantic-segmentation",
            "MrNeRF/awesome-3D-gaussian-splatting",
            "nerfstudio-project/nerfstudio",
            "nounsai/nouns-ai-sd-server",
            "Nutlope/restorePhotos",
            "NVlabs/instant-ngp",
            "opencv/opencv",
            "openMVG/awesome_3DReconstruction_list",
            "openphotogrammetry/meshroomcl",
            "princeton-vl/infinigen",
            "reidenong/ComicPanelSegmentation",
            "risteon/blender_kitti",
            "roboflow/sports",
            "SBCV/Blender-Addon-Photogrammetry-Importer",
            "sczhou/CodeFormer",
            "sugaith/react-three-fiber-shader-galaxy",
            "tesseract-ocr/tesseract",
            "ThreeHats/auto-wall",
            "tyler-simons/BackgroundRemoval",
            "uhlik/bpy",
            "Vrroom/segment-anything-comic",
            "WangFeng18/3d-gaussian-splatting",
            "yformer/EfficientSAM"
        ]
    },
    {
        "name": "Ontology",
        "description": "RDF, OWL, SKOS, BFO knowledge graphs, and deterministic entity resolution. Q-anchor: knowledge graph / Q3249551 (Wikidata).",
        "members": [
            "StuartJAtkinson/Atelier-Synthesis",
            "StuartJAtkinson/ontology-marvel",
            "StuartJAtkinson/place-time",
            "StuartJAtkinson/sparql.anything",
            "StuartJAtkinson/stardog",
            "AIRI-Institute/AriGraph",
            "AngryLoki/wikidata-graph-builder",
            "apache/stanbol",
            "asanchez75/opencyc",
            "boogheta/Marvel",
            "bovlb/opencyc",
            "CommonCoreOntology/CommonCoreOntologies",
            "DerwenAI/kglab",
            "DH-Center-Tuebingen/ThesauRex",
            "emreparker/marvel-comics",
            "FAIRsharing/subject-ontology",
            "giacomodecolle/CCO-design-patterns",
            "gregfowlerphd/PornO",
            "gsi-upm/sematch",
            "iAmmarTahir/KnowledgeGraphGPT",
            "INCATools/ontology-development-kit",
            "information-artifact-ontology/IAO",
            "jneubert/skos-history",
            "jprante/elasticsearch-analysis-skos",
            "lanthaler/Hydra",
            "mshd/wikitree",
            "NatLibFi/Skosmos",
            "neostrange/text2graphs",
            "NucleoidAI/Nucleoid",
            "OntoUML/ontouml-models",
            "open-metadata/OpenMetadata",
            "OpenSKOS/OpenSKOS",
            "OutlierVentures/QTM-Interface",
            "Piazzi/Onto4ALL",
            "princeton-nlp/PURE",
            "RDFLib/graph-pattern-learner",
            "RDFLib/rdflib",
            "schemaorg/schemaorg",
            "semantalytics/awesome-semantic-web",
            "semanticarts/gist",
            "simonjupp/skoseditor",
            "SPARQL-Anything/sparql.anything",
            "SteveHedden/kg_llm",
            "ukparliament/ontologies",
            "Wikidata-Toolkit/Wikidata-Toolkit",
            "Wikidata/soweego",
            "Wikidata/StrepHit",
            "wikitree-website/wikitree",
            "wstrinz/R2RDF",
            "wyl-willing/MindMap"
        ]
    },
    {
        "name": "Geospatial & Mapping",
        "description": "H3 spatial-temporal indexing (place-time), tectonic/terrain models, and applied OSM globe-to-print products (map-merch).",
        "members": [
            "StuartJAtkinson/map-merch",
            "StuartJAtkinson/place-time",
            "alyssaxuu/mapus",
            "c2g-dev/city2graph",
            "CesiumGS/cesium",
            "chrieke/prettymapp",
            "crazycapivara/docker-kepler.gl",
            "DoFabien/OsmGo",
            "domlysz/BlenderGIS",
            "Esri/awesome-arcgis-developers",
            "Fil/d3-geo-voronoi",
            "frajazz/gaiasandbox",
            "gboeing/osmnx",
            "GPlates/gplately",
            "GPSBabel/gpsbabel",
            "graphhopper/graphhopper",
            "joewdavies/geoblender",
            "louis-e/arnis",
            "marceloprates/prettymaps",
            "markmarkoh/datamaps",
            "Mindwerks/worldengine",
            "nkarasiak/qgis-mcp",
            "onthegomap/planetiler",
            "open-indoor/openindoor6",
            "opengeos/geoai",
            "opengeos/GeoLibre",
            "organicmaps/organicmaps",
            "OSMBuildings/OSMBuildings",
            "placekit/autocomplete-js",
            "plandex/wikimapia-api-py",
            "RichardGSchmidt/GroundGrowing",
            "StrandedKitty/planetiler",
            "StrandedKitty/straight-skeleton",
            "StrandedKitty/streets-gl",
            "sysoppl/Cities-Skylines-heightmap-generator",
            "tordanik/OSM2World"
        ]
    },
    {
        "name": "Business",
        "description": "CRM, ERP data investigations, Wardley strategy, and applied commercial apps.",
        "members": [
            "StuartJAtkinson/chemeter-data",
            "StuartJAtkinson/map-merch",
            "craibuc/PsCrystal",
            "mmccaff/PlacesToPostYourStartup",
            "nounsDAO/nouns-monorepo",
            "opencompany/awesome-open-company",
            "stripe/stripe-python",
            "twentyhq/twenty",
            "twilio/twilio-python",
            "wardley-maps-community/awesome-wardley-maps"
        ]
    },
    {
        "name": "Civic & Public Affairs",
        "description": "Public sector, gov data, civic tech — domain-specific tooling for civic workflows.",
        "members": [
            "StuartJAtkinson/canvassing-planner",
            "StuartJAtkinson/democracy-watcher",
            "StuartJAtkinson/organised-commons",
            "Betree/democracy-watcher",
            "catalyst-cooperative/pudl",
            "co-cddo/federated-api-model",
            "decidim/decidim",
            "DemocracyOS/democracyos",
            "drewrwilson/toolsforactivism",
            "Ideosorter/ideosorter.github.io",
            "localgovdrupal/localgov",
            "nglgzz/awesome-clean-tech",
            "virgesmith/UKCensusAPI"
        ]
    },
    {
        "name": "Lifelogging",
        "description": "Quantified-self, genealogy, private contacts, and timeline aggregation. Presentation layer fed by the Ingestion hub. Q-anchor: quantified self / Q5805249.",
        "members": [
            "StuartJAtkinson/aw-watcher-media-player",
            "StuartJAtkinson/aw-watcher-netstatus",
            "StuartJAtkinson/blackbook",
            "StuartJAtkinson/Genealogy",
            "StuartJAtkinson/timeliner",
            "StuartJAtkinson/timelinize",
            "2e3s/aw-watcher-media-player",
            "ActivityWatch/activitywatch",
            "alterm4nn/ChronoZoom",
            "amandasaurus/gedcom-rdf",
            "bcbernardo/aw-watcher-ask",
            "dedicatedcode/reitti",
            "djhenderson/pywikitree",
            "FamilySearch/gedcomx",
            "genea-app/genea-app",
            "Gjacquenot/gedcomTools",
            "johnandrea/compare-trees",
            "madprime/python-gedcom",
            "mholt/timeliner",
            "NilSilva/simklExporter",
            "rhamerly/webmapper",
            "rhiaro/sloph",
            "RobPavey/wikitree-sourcer",
            "sameersismail/aw-watcher-netstatus",
            "Serg-Norseman/GEDKeeper",
            "ShammyLevva/FTAnalyzer",
            "timelinize/timelinize",
            "vmiklos/ged2dot",
            "wikitree/wikitree-api",
            "wikitree/wikitree-browser-extension",
            "wikitree/wikitree-dynamic-tree",
            "woop/awesome-quantified-self",
            "zippytyro/Interests-network-graph"
        ]
    },
    {
        "name": "Media & Acquisition",
        "description": "Media tracking (yamtrack), comic/manga/anime libraries, and Rung 6 leisure-media downloaders & cross-service watch-state sync.",
        "members": [
            "StuartJAtkinson/yamtrack",
            "AceFire6/ordered-arrowverse",
            "aliyss/syncribullet",
            "anshumanv/awesome-anime-sources",
            "authenticname/simkl_to_trakt_history",
            "aviranzerioniac/awesome-piracy",
            "Chocobozzz/PeerTube",
            "clsid2/mpc-hc",
            "comictagger/comictagger",
            "damienhaynes/TraktRater",
            "DarrenWillows/-Reverse-Playlist-Order-for-YouTube",
            "DieselTech/CBL-ReadingLists",
            "EMACC99/mangadex",
            "immich-app/immich",
            "insomniachi/Totoro",
            "internetarchive/bookreader",
            "jellyfin/jellyfin-desktop",
            "jellyfin/jellyfin-plugin-simkl",
            "manami-project/anime-offline-database",
            "manami-project/manami",
            "manga109/panel-order-estimator",
            "mihonapp/mihon",
            "NilSilva/simklExporter",
            "ollm/OpenComic",
            "openaudible/openaudible",
            "pedrovgs/DeepPanel",
            "qbittorrent/qBittorrent",
            "ragavsachdeva/magi",
            "RyanYuuki/AnymeX",
            "SIMKL/API",
            "SIMKL/Search-Chrome-extension",
            "Suwayomi/Suwayomi-Server",
            "TagStudioDev/TagStudio",
            "trossr32/sonarr-radarr-lidarr-autosearch-browser-extension",
            "TypeType-Video/TypeType",
            "veekaybee/viberary",
            "yt-dlp/yt-dlp"
        ]
    },
    {
        "name": "Health",
        "description": "Exercise, gym equipment ontology, wearables, and training tracking.",
        "members": [
            "StuartJAtkinson/traintenance",
            "Google-Health-API/ossapps",
            "HabitRPG/habitica",
            "mealie-recipes/mealie",
            "nebulabio/gluco",
            "NightscoutFoundation/xDrip",
            "yuhonas/free-exercise-db"
        ]
    },
    {
        "name": "Travel",
        "description": "Trip planning, itineraries, transit routing, and location intelligence.",
        "members": [
            "StuartJAtkinson/travel-planner",
            "dmsl/anyplace",
            "grote/Transportr",
            "open-wanderer/wanderer",
            "public-transport/transitous"
        ]
    },
    {
        "name": "Video",
        "description": "Browser-based loudness/transcript auto-editing, clip review, scene detection, and Insta360 workflows.",
        "members": [
            "StuartJAtkinson/ClipsReview",
            "StuartJAtkinson/video-autoeditor",
            "StuartJAtkinson/VTuberLIVE",
            "169/intelli-video",
            "alex-plekhanov/insvtools",
            "Breakthrough/PySceneDetect",
            "fal-ai-community/video-starter-kit",
            "harry0703/MoneyPrinterTurbo",
            "Insta360Develop/Desktop-MediaSDK-Cpp",
            "lumalabs/ComfyUI-LumaAI-API",
            "n00mkrad/flowframes",
            "obsproject/obs-studio",
            "OpenNewsLabs/autoEdit_2",
            "sindresorhus/awesome-whisper",
            "whmou/insta360-auto-converter",
            "WyattBlue/auto-editor"
        ]
    },
    {
        "name": "Games — TTRPG",
        "description": "Tabletop role-playing — campaign builders, char sheets, VTT bridging, and dungeon/fantasy map generators.",
        "members": [
            "StuartJAtkinson/crlngn-ddb-bridge",
            "StuartJAtkinson/dae",
            "StuartJAtkinson/ddb-importer",
            "StuartJAtkinson/dnd-aFirstStep",
            "StuartJAtkinson/dnd-aMagaAdventure",
            "StuartJAtkinson/dnd-session-recorder",
            "StuartJAtkinson/foundry-mcp-bridge",
            "StuartJAtkinson/foundry-vtt-ddb-bridge",
            "StuartJAtkinson/lib-wrapper",
            "StuartJAtkinson/media-optimizer",
            "StuartJAtkinson/midi-qol",
            "StuartJAtkinson/monks-active-tiles",
            "StuartJAtkinson/socketlib",
            "StuartJAtkinson/swipe-vtt",
            "adambdooley/foundry-vtt-mcp",
            "Azgaar/Armoria",
            "Azgaar/Fantasy-Map-Generator",
            "BenPyton/ProceduralDungeon",
            "bluetyson/donjonrp",
            "ColdSnickersBar/DungeonGeneration",
            "crlngn/crlngn-ddb-bridge",
            "crlngn/swipe-vtt",
            "dovrosenberg/fvtt-campaign-builder",
            "farling42/foundryvtt-socketlib",
            "felddy/foundryvtt-docker",
            "foundryvtt/foundryvtt",
            "foundryvtt/foundryvtt-cli",
            "halftheopposite/graph-dungeon-generator",
            "HydrolienF/Underilla",
            "ironmonk108/monks-active-tiles",
            "JnyJny/DungeonGenerator2",
            "jongallant/DungeonGenerator",
            "kakaroto/Beyond20",
            "KibblesTasty/kibbles-compendium-of-legends-and-legacies",
            "kurara-ara/dummy-sheet",
            "mikemol/donjonrp",
            "MrPrimate/ddb-importer",
            "open5e/open5e",
            "owlbear-rodeo/owlbear-rodeo-legacy",
            "rpgtex/DND-5e-LaTeX-Template",
            "ruipin/fvtt-lib-wrapper",
            "shun126/DungeonGenerator",
            "SolAnna7/TaurusDungeonGenerator",
            "TavernAI/TavernAI-v1",
            "The-RavenKing/Chronicle-Keeper",
            "VTTAssets/vtta-dndbeyond",
            "watabou/TownGeneratorOS",
            "ytnrvdf/wha-spell-simulator"
        ]
    },
    {
        "name": "Games — Library",
        "description": "Cross-store game library aggregator (Playnite / BigBox / LaunchBox style) and HowLongToBeat backlog tracking, led by playnite-distill.",
        "members": [
            "StuartJAtkinson/playnite-distill",
            "StuartJAtkinson/SteamScrape",
            "airscripts/awesome-steam-deck",
            "Depressurizer/Depressurizer",
            "dragoonDorise/EmuDeck",
            "JosefNemec/Playnite",
            "SteamDatabase/steamdb.info-issues",
            "SteamGridDB/SGDBoop"
        ]
    },
    {
        "name": "Games — Info & Wiki",
        "description": "Universal datamined game reference (official IDs for characters, abilities, items, quests, locations, achievements, formulas) with UI styling only.",
        "members": [
            "StuartJAtkinson/BlossomsPokemonGoManager",
            "StuartJAtkinson/game-across-the-obelisk",
            "StuartJAtkinson/game-eversiege",
            "StuartJAtkinson/game-final-fantasy-xiv",
            "StuartJAtkinson/game-guild-wars",
            "StuartJAtkinson/game-zelda-botw",
            "StuartJAtkinson/Pokedex-RL",
            "StuartJAtkinson/PokeManager",
            "adriantwarog/Pokedex-RL",
            "cglatot/PokeManager",
            "Dyrati/obababot",
            "karashiiro/xiv-resources",
            "Lothrik/diablo4-build-calc",
            "lucasbento/graphql-pokemon",
            "Marlamin/wow.tools.local",
            "MrCheeze/botw-tools",
            "PathOfBuildingCommunity/PathOfBuilding",
            "pogo-account-checker/Pogo-Account-Checker",
            "PoGo-Devs/PoGo-3D-Assets",
            "PokeAPI/pokeapi",
            "PokeAPI/pokebase",
            "pokemondb/database",
            "PokemonGoers/PokeData",
            "PokemonGoF/PokemonGo-Bot",
            "rubenvereecken/pokemongo-api",
            "SGrondin/botwr",
            "stefanuros/ror2-item-cheat-sheet",
            "tobiasbueschel/awesome-pokemon",
            "tristannottelman/Sulpog",
            "Wolfsblvt/BlossomsPokemonGoManager",
            "WoWAnalyzer/WoWAnalyzer"
        ]
    },
    {
        "name": "Games — Checklists",
        "description": "Playthrough, missables, and 100% completion checklists keyed to official datamined IDs and auto-ticked from save files, account APIs, or HowLongToBeat.",
        "members": [
            "StuartJAtkinson/EldenRingMap",
            "StuartJAtkinson/game-baldurs-gate-3",
            "dunajevs/GoDex",
            "Dyrati/Golden-Sun-Password-Transfer",
            "egormagurin/EldenRingMap",
            "joric/maps",
            "olivi-eh/xivtodo",
            "RainingChain/PkCompletionist",
            "V1P3R-FMG/free-map-genie"
        ]
    },
    {
        "name": "Games — Mods & Runtime",
        "description": "Mod-to-save synchronisation (syncmods), in-game plugins and overlays (loot filters, WoW/FFXIV addons, DFHack), save managers, engines, and decompilations.",
        "members": [
            "StuartJAtkinson/d4lf-personal",
            "StuartJAtkinson/FFXIVPlugin",
            "StuartJAtkinson/rood-boi",
            "StuartJAtkinson/rood-reverse",
            "StuartJAtkinson/wow-sja-addon",
            "StuartJAtkinson/XIVSlothCombo",
            "AdrianCassar/xenia-canary",
            "Albeoris/Memoria",
            "cardosoandre/WorldHubManager",
            "Critical-Impact/InventoryTools",
            "Daemeous/rood-boi",
            "daenvil/TreeGraphDrawer",
            "DFHack/dfhack",
            "Dwarf-Therapist/Dwarf-Therapist",
            "EreHuc/Tetra-Master-JS",
            "FoxdieTeam/mgs_reversing",
            "Gh0stBlade/KAIN2",
            "godotengine/godot",
            "heroiclabs/nakama",
            "josh-perry/Tetra-Master-Clone",
            "Nik-Potokar/XIVSlothCombo",
            "noprompt/rood-boi",
            "NotAdam/Lumina",
            "noxifoxi/SoulsSpeedruns-Save-Organizer",
            "omgftw/DarkSoulsSaveManager",
            "openblack/openblack",
            "OpenMW/openmw",
            "PWhiddy/PokemonRedExperiments",
            "ser-pounce/rood-reverse",
            "ThomasAusHH/D4_Item_Detective",
            "topher-au/Farplane",
            "una-xiv/umbra",
            "vini-guerrero/godot_game_tools",
            "wandersonareis/Pulse",
            "WowUp/WowUp",
            "xenia-project/xenia",
            "xivapi/xivapi.com",
            "XProger/OpenLara"
        ]
    },
    {
        "name": "Games — Collectibles",
        "description": "Physical card/figure collection tracking, led by tcg-collection-planner.",
        "members": [
            "StuartJAtkinson/tcg-collection-planner",
            "jessejputnam/card-collector",
            "MagicTheGathering/mtg-api",
            "MagicTheGathering/mtg-sdk-python"
        ]
    }
]


def main() -> int:
    source = "GITHUB_LISTS_TOKEN env var" if os.environ.get("GITHUB_LISTS_TOKEN") else "Infisical API"
    github_token = fetch_github_token_from_infisical()
    print(f"PAT resolved via {source} (length {len(github_token)} chars)")

    gql = _GitHubGQLSession(github_token)
    existing_lists = fetch_existing_lists(gql)
    print(f"Pre-existing viewer lists: {len(existing_lists)}")

    existing_item_lists: dict[str, set[str]] = {}
    for lst_node in existing_lists.values():
        lid = lst_node["id"]
        for item in (lst_node.get("items", {}).get("nodes") or []):
            if item and item.get("id"):
                existing_item_lists.setdefault(item["id"], set()).add(lid)

    created, reused, descriptions_updated = 0, 0, 0
    managed_list_ids: set[str] = set()
    list_id_by_name: dict[str, str] = {}

    for spec in LISTS:
        existing = existing_lists.get(spec["name"])
        if existing:
            lst = existing
            reused += 1
            print(f"= {spec['name']:34s} reused ({lst['slug']})")
            if (existing.get("description") or "") != spec["description"]:
                gql.call(GQL_UPDATE_LIST, {"listId": lst["id"], "description": spec["description"]})
                descriptions_updated += 1
                print("  description updated")
        else:
            res = gql.call(
                GQL_CREATE_LIST,
                {"name": spec["name"], "description": spec["description"], "isPrivate": False},
            )
            lst = res["createUserList"]["list"]
            created += 1
            print(f"+ {spec['name']:34s} created ({lst['slug']})")
        managed_list_ids.add(lst["id"])
        list_id_by_name[spec["name"]] = lst["id"]

    live_slugs = [
        slug
        for spec in LISTS
        for slug in spec["members"]
        if slug not in ASPIRATIONAL
    ]
    members_aspirational = sum(
        1 for spec in LISTS for slug in spec["members"] if slug in ASPIRATIONAL
    )

    print(f"Resolving {len(set(live_slugs))} unique repositories in GraphQL batches...")
    resolved = resolve_repo_ids(live_slugs, gql)

    desired_managed_lists: dict[str, set[str]] = {}
    skipped_details: list[str] = []
    members_skipped = 0
    for spec in LISTS:
        lid = list_id_by_name[spec["name"]]
        for slug in spec["members"]:
            if slug in ASPIRATIONAL:
                continue
            rid = resolved.get(slug)
            if rid is None:
                members_skipped += 1
                skipped_details.append(f"  - {spec['name']}: {slug} (404)")
                continue
            node_id, _ = rid
            desired_managed_lists.setdefault(node_id, set()).add(lid)

    mutations = compute_membership_mutations(
        existing_item_lists, desired_managed_lists, managed_list_ids
    )
    unchanged = len(desired_managed_lists) - sum(
        1 for item_id, _ in mutations if item_id in desired_managed_lists
    )
    print(f"Syncing {len(mutations)} changed repository list assignments ({unchanged} already up-to-date)...")

    for idx, (item_id, final_list_ids) in enumerate(mutations, 1):
        gql.call(GQL_UPDATE_LISTS, {"itemId": item_id, "listIds": final_list_ids})
        if idx % 100 == 0 or idx == len(mutations):
            print(f"  [{idx}/{len(mutations)}] synced")

    print()
    print(f"Lists:   {created} created, {reused} reused, {descriptions_updated} descriptions updated (total managed: {len(LISTS)})")
    print(
        f"Repos:   {len(desired_managed_lists)} resolved, {len(mutations)} updated, "
        f"{unchanged} unchanged, {members_skipped} skipped, {members_aspirational} aspirational"
    )
    if skipped_details:
        print("\nSkipped (404 / renamed / deleted upstream):")
        for line in skipped_details:
            print(line)

    return 0


if __name__ == "__main__":
    sys.exit(main())
