"""Folder-style Amazon DataZone browser: domain › projects › environments & members."""

from __future__ import annotations

from typing import Any

from rich.markup import escape
from textual import work
from textual.binding import Binding

from awsnav.catalog import ItemContext
from awsnav.formatting import format_cell
from awsnav.ui.common import TableScreen, error_text


def _paginate(ctx, region: str | None, op: str, result_key: str, **params: Any) -> tuple[list[dict[str, Any]], bool]:
    """All items of a paginated DataZone list call, capped at ``--max-items``."""
    paginator = ctx.client("datazone", region).get_paginator(op)
    raw = paginator.paginate(**params, PaginationConfig={"MaxItems": ctx.max_items}).build_full_result()
    return list(raw.get(result_key) or []), "NextToken" in raw or "nextToken" in raw


def _when(value: Any) -> str:
    return value.strftime("%Y-%m-%d %H:%M") if hasattr(value, "strftime") else format_cell(value or "")


class _DataZoneScreen(TableScreen):
    BINDINGS = TableScreen.BINDINGS + [Binding("r", "reload", "Refresh")]

    def __init__(self, domain_id: str, domain_name: str | None = None, region: str | None = None) -> None:
        super().__init__()
        self.domain_id = domain_id
        self.domain_name = domain_name or domain_id
        # The domain lives in one region; keep using it even if Ctrl+G changes the current one.
        self.pinned_region = region
        self.truncated = False
        self.loaded = False

    def on_mount(self) -> None:
        super().on_mount()
        self.action_reload()

    def reload_for_region(self) -> None:
        if self.pinned_region is None:
            self.action_reload()

    def action_reload(self) -> None:
        self.table.loading = True
        self.status.ok("Loading…")
        self._load()

    @work(thread=True, exclusive=True, exit_on_error=False)
    def _load(self) -> None:
        try:
            data = self.fetch()
        except Exception as exc:  # noqa: BLE001
            self.from_thread(self._failed, error_text(exc))
            return
        self.from_thread(self._loaded, data)

    def _failed(self, message: str) -> None:
        self.table.loading = False
        self.set_rows([], [])
        self.status.error(message)

    def _loaded(self, data: Any) -> None:
        self.table.loading = False
        self.loaded = True
        self.show(data)

    def fetch(self) -> Any:
        raise NotImplementedError

    def show(self, data: Any) -> None:
        raise NotImplementedError

    def open_detail(self, item: Any, operation: str, params: dict[str, Any], items_key: str, title: str, reload=None) -> None:
        from awsnav.ui.screens import DetailScreen

        ctx = ItemContext("datazone", operation, params, items_key, region=self.pinned_region)
        self.app.push_screen(DetailScreen(item, ctx, title=title, reload=reload))


class DataZoneProjectsScreen(_DataZoneScreen):
    """Every project of a domain; Enter opens one like a folder."""

    BINDINGS = _DataZoneScreen.BINDINGS + [
        Binding("i", "info", "Project details"),
        Binding("D", "domain", "Domain details"),
    ]

    def crumbs_text(self) -> str:
        return f"[b]datazone[/b] › {escape(self.domain_name)} › projects"

    def fetch(self) -> tuple[list[dict[str, Any]], bool]:
        return _paginate(self.app.ctx, self.pinned_region, "list_projects", "items", domainIdentifier=self.domain_id)

    def show(self, data: tuple[list[dict[str, Any]], bool]) -> None:
        projects, self.truncated = data
        rows = []
        for p in sorted(projects, key=lambda p: str(p.get("name", "")).lower()):
            cells = [
                "▸ " + str(p.get("name", "")),
                format_cell(p.get("projectStatus", "")),
                format_cell(p.get("description", "")),
                _when(p.get("updatedAt") or p.get("createdAt")),
                str(p.get("id", "")),
            ]
            rows.append((cells, " ".join(cells), p))
        self.set_rows(["Project", "Status", "Description", "Updated", "Id"], rows)

    def on_rows_rendered(self, shown: int, total: int) -> None:
        if not self.loaded:
            return
        more = " · [yellow]truncated (--max-items)[/yellow]" if self.truncated else ""
        self.status.ok(f"{shown} of {total} projects{more} · Enter: open · i: project details · D: domain details")

    def open_payload(self, project: Any) -> None:
        self.app.push_screen(DataZoneProjectScreen(self.domain_id, project, domain_name=self.domain_name, region=self.pinned_region))

    def action_info(self) -> None:
        project = self.highlighted_payload()
        if project:
            params = {"domainIdentifier": self.domain_id, "identifier": project["id"]}
            self.open_detail(project, "ListProjects", {"domainIdentifier": self.domain_id}, "items", "Projects", ("datazone", "GetProject", params))

    def action_domain(self) -> None:
        item = {"id": self.domain_id, "name": self.domain_name}
        self.open_detail(item, "ListDomains", {}, "items", "Domains", ("datazone", "GetDomain", {"identifier": self.domain_id}))


class DataZoneProjectScreen(_DataZoneScreen):
    """A project's environments and members in one filterable table."""

    BINDINGS = _DataZoneScreen.BINDINGS + [Binding("i", "info", "Project details")]

    def __init__(self, domain_id: str, project: dict[str, Any], *, domain_name: str | None = None, region: str | None = None) -> None:
        super().__init__(domain_id, domain_name, region)
        self.project = project
        self.project_id = project["id"]
        self.counts = (0, 0)
        self.errors: list[str] = []

    @property
    def list_params(self) -> dict[str, str]:
        return {"domainIdentifier": self.domain_id, "projectIdentifier": self.project_id}

    def crumbs_text(self) -> str:
        name = self.project.get("name") or self.project_id
        return f"[b]datazone[/b] › {escape(self.domain_name)} › {escape(str(name))}"

    def fetch(self) -> dict[str, Any]:
        ctx = self.app.ctx
        out: dict[str, Any] = {"environments": [], "members": [], "errors": [], "truncated": False}
        # Each half is independent: missing permission for one must not hide the other.
        try:
            out["environments"], t = _paginate(ctx, self.pinned_region, "list_environments", "items", **self.list_params)
            out["truncated"] |= t
        except Exception as exc:  # noqa: BLE001
            out["errors"].append(f"environments: {error_text(exc)}")
        try:
            out["members"], t = _paginate(ctx, self.pinned_region, "list_project_memberships", "members", **self.list_params)
            out["truncated"] |= t
        except Exception as exc:  # noqa: BLE001
            out["errors"].append(f"members: {error_text(exc)}")
        for member in out["members"]:
            member["displayName"] = self._member_name(member)
        return out

    def _member_name(self, member: dict[str, Any]) -> str:
        """Readable name for a membership; DataZone only returns profile ids."""
        details = member.get("memberDetails") or {}
        client = self.app.ctx.client("datazone", self.pinned_region)
        try:
            if "user" in details:
                prof = client.get_user_profile(domainIdentifier=self.domain_id, userIdentifier=details["user"]["userId"])
                d = prof.get("details") or {}
                if "sso" in d:
                    sso = d["sso"]
                    full = " ".join(x for x in (sso.get("firstName"), sso.get("lastName")) if x)
                    return f"{sso.get('username', '')} ({full})" if full else sso.get("username", "")
                if "iam" in d:
                    return d["iam"].get("arn", "")
            elif "group" in details:
                prof = client.get_group_profile(domainIdentifier=self.domain_id, groupIdentifier=details["group"]["groupId"])
                return prof.get("groupName", "")
        except Exception:  # noqa: BLE001 - names are a nicety; fall back to the id
            pass
        return ""

    def show(self, data: dict[str, Any]) -> None:
        self.truncated = data["truncated"]
        self.errors = data["errors"]
        envs, members = data["environments"], data["members"]
        self.counts = (len(envs), len(members))
        rows = []
        for env in sorted(envs, key=lambda e: str(e.get("name", "")).lower()):
            where = "/".join(x for x in (env.get("awsAccountId"), env.get("awsAccountRegion")) if x)
            cells = [
                "environment",
                str(env.get("name", "")),
                format_cell(env.get("status", "")),
                where,
                str(env.get("id", "")),
            ]
            rows.append((cells, " ".join(cells), ("env", env)))
        for m in members:
            details = m.get("memberDetails") or {}
            kind = "group" if "group" in details else "user"
            mid = (details.get(kind) or {}).get(f"{kind}Id", "")
            cells = [
                f"member ({kind})",
                m.get("displayName") or mid,
                format_cell(m.get("designation", "")),
                "",
                mid,
            ]
            rows.append((cells, " ".join(cells), ("member", m)))
        self.set_rows(["Type", "Name", "Status / designation", "Account / region", "Id"], rows)
        if self.errors:
            self.status.error(" · ".join(self.errors))

    def on_rows_rendered(self, shown: int, total: int) -> None:
        if not self.loaded or self.errors:
            return
        envs, members = self.counts
        more = " · [yellow]truncated (--max-items)[/yellow]" if self.truncated else ""
        self.status.ok(
            f"{envs} environments, {members} members ({shown} shown){more} · Enter: details · i: project details · / to filter"
        )

    def open_payload(self, payload: Any) -> None:
        kind, item = payload
        if kind == "env":
            reload = ("datazone", "GetEnvironment", {"domainIdentifier": self.domain_id, "identifier": item["id"]})
            self.open_detail(item, "ListEnvironments", self.list_params, "items", "Environments", reload)
        else:
            self.open_detail(item, "ListProjectMemberships", self.list_params, "members", "Members")

    def action_info(self) -> None:
        params = {"domainIdentifier": self.domain_id, "identifier": self.project_id}
        self.open_detail(self.project, "ListProjects", {"domainIdentifier": self.domain_id}, "items", "Projects", ("datazone", "GetProject", params))
