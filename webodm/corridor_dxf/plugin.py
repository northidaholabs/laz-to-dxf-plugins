"""WebODM plugin entry point for North Idaho Labs Corridor 3D DXF extraction."""

from __future__ import annotations

import json
import tempfile
import uuid
from pathlib import Path
from typing import Any

from app.models import Task
from app.plugins import Menu, MountPoint, PluginBase
from django.contrib.auth.decorators import login_required
from django.http import FileResponse, Http404, HttpRequest, HttpResponse, JsonResponse
from django.shortcuts import render
from django.views.decorators.http import require_GET, require_POST

from .corridor_client import CorridorClient, CorridorError
from .runner import (
    HOSTED_URL,
    LOCAL_URL,
    RunnerConfig,
    read_status,
    resolve_artifact_path,
    start_task_extraction_async,
)

TASK_JOB_TYPES = ("corridor", "thermal_pv", "canopy")
UPLOAD_JOB_TYPES = ("gpr", "sonar")
UPLOAD_EXTS = {
    "gpr": (".dzt", ".dt1", ".rd3", ".npy", ".npz", ".csv", ".png", ".jpg", ".jpeg", ".tif", ".tiff"),
    "sonar": (".csv", ".xyz", ".txt", ".tsv", ".tif", ".tiff", ".las", ".laz"),
}

MIME_BY_ARTIFACT = {
    "zip": "application/zip",
    "dxf": "application/dxf",
    "geojson": "application/geo+json",
    "csv": "text/csv; charset=utf-8",
    "qa_html": "text/html; charset=utf-8",
    "qa_json": "application/json",
    "summary": "text/plain; charset=utf-8",
    "classified_laz": "application/octet-stream",
    "gpkg": "application/geopackage+sqlite3",
    "receipt": "application/json",
}


class Plugin(PluginBase):
    def main_menu(self) -> list[Menu]:
        return [Menu("North Idaho Labs DXF", self.public_url(""), "fa fa-road fa-fw")]

    def _load_cfg(self, user: Any) -> RunnerConfig:
        ds = self.get_user_data_store(user)
        return RunnerConfig(
            mode=str(ds.get_string("mode", default="hosted")),
            hosted_url=str(ds.get_string("hosted_url", default=HOSTED_URL)),
            local_url=str(ds.get_string("local_url", default=LOCAL_URL)),
            token=str(ds.get_string("token", default="")),
            local_token=str(ds.get_string("local_token", default="")),
        )

    def _save_cfg(self, user: Any, data: dict[str, Any]) -> RunnerConfig:
        ds = self.get_user_data_store(user)
        cur = self._load_cfg(user)
        mode = str(data.get("mode", cur.mode)).strip()
        if mode not in ("hosted", "local"):
            raise ValueError("mode must be 'hosted' or 'local'")
        hosted_url = str(data.get("hosted_url", cur.hosted_url)).strip() or HOSTED_URL
        local_url = str(data.get("local_url", cur.local_url)).strip() or LOCAL_URL
        token = str(data["token"]).strip() if "token" in data and data["token"] is not None else cur.token
        local_token = (
            str(data["local_token"]).strip() if "local_token" in data and data["local_token"] is not None else cur.local_token
        )
        ds.set_string("mode", mode)
        ds.set_string("hosted_url", hosted_url)
        ds.set_string("local_url", local_url)
        ds.set_string("token", token)
        ds.set_string("local_token", local_token)
        return RunnerConfig(
            mode=mode,
            hosted_url=hosted_url,
            local_url=local_url,
            token=token,
            local_token=local_token,
        )

    def _authorized_task(self, request: HttpRequest, task_id: str) -> Task:
        try:
            task = Task.objects.select_related("project").get(pk=task_id)
        except Task.DoesNotExist as exc:
            raise Http404("task not found") from exc
        if not request.user.has_perm("view_project", task.project):
            raise Http404("task not found")
        return task

    def _task_asset_and_out_dir(self, task: Task, job_type: str = "corridor") -> tuple[Path | None, Path | None]:
        if job_type == "thermal_pv":
            asset_name = "odm_orthophoto.tif"
            subdir = "thermal_pv_dxf"
        elif job_type == "canopy":
            asset_name = "georeferenced_model.laz"
            subdir = "canopy_dxf"
        else:
            asset_name = "georeferenced_model.laz"
            subdir = "corridor_dxf"
        try:
            asset_str = task.get_asset_download_path(asset_name)
        except Exception:  # noqa: BLE001
            return None, None
        if not asset_str:
            return None, None
        asset_path = Path(asset_str)
        if not asset_path.is_file():
            return None, None
        return asset_path, asset_path.parent / subdir

    def _task_laz_and_out_dir(self, task: Task) -> tuple[Path | None, Path | None]:
        return self._task_asset_and_out_dir(task, "corridor")

    def _upload_root(self, user: Any) -> Path:
        try:
            from django.conf import settings

            media_root = Path(getattr(settings, "MEDIA_ROOT", "") or tempfile.gettempdir())
        except Exception:  # noqa: BLE001
            media_root = Path(tempfile.gettempdir())
        root = media_root / "nilabs_corridor_dxf" / f"user_{getattr(user, 'id', 'anon')}"
        root.mkdir(parents=True, exist_ok=True)
        return root

    def _upload_job_dir(self, user: Any, job_id: str) -> Path:
        cleaned = "".join(ch for ch in job_id if ch.isalnum() or ch in "-_")
        if not cleaned or cleaned != job_id:
            raise Http404("upload job not found")
        return self._upload_root(user) / cleaned

    def app_mount_points(self) -> list[MountPoint]:
        @login_required
        def home_view(request: HttpRequest) -> HttpResponse:
            return render(
                request,
                self.template_path("app.html"),
                {
                    "title": "North Idaho Labs: LAZ 3D DXF, Thermal PV, GPR, Sonar and Forestry",
                    "api_base": f"/api/plugins/{self.get_name()}",
                },
            )

        return [MountPoint(r"$", home_view)]

    def api_mount_points(self) -> list[MountPoint]:
        plugin = self

        @login_required
        def settings_view(request: HttpRequest) -> JsonResponse:
            if request.method == "GET":
                cfg = plugin._load_cfg(request.user)
                return JsonResponse(
                    {
                        "mode": cfg.mode,
                        "hosted_url": cfg.hosted_url,
                        "local_url": cfg.local_url,
                        "has_token": bool(cfg.token),
                        "has_local_token": bool(cfg.local_token),
                    }
                )
            if request.method == "POST":
                try:
                    payload = json.loads(request.body.decode("utf-8") or "{}")
                    cfg = plugin._save_cfg(request.user, payload)
                except (ValueError, UnicodeDecodeError) as exc:
                    return JsonResponse({"error": str(exc)}, status=400)
                return JsonResponse(
                    {
                        "ok": True,
                        "mode": cfg.mode,
                        "hosted_url": cfg.hosted_url,
                        "local_url": cfg.local_url,
                        "has_token": bool(cfg.token),
                        "has_local_token": bool(cfg.local_token),
                    }
                )
            return JsonResponse({"error": "method not allowed"}, status=405)

        @login_required
        @require_POST
        def auth_code_view(request: HttpRequest) -> JsonResponse:
            try:
                payload = json.loads(request.body.decode("utf-8") or "{}")
            except (ValueError, UnicodeDecodeError):
                return JsonResponse({"error": "invalid JSON"}, status=400)
            email = str(payload.get("email") or "").strip()
            cfg = plugin._load_cfg(request.user)
            client = CorridorClient(cfg.hosted_url, user_agent="nil-corridor-webodm/0.3")
            try:
                return JsonResponse(client.request_code(email))
            except CorridorError as exc:
                return JsonResponse({"error": str(exc)}, status=400)

        @login_required
        @require_POST
        def auth_verify_view(request: HttpRequest) -> JsonResponse:
            try:
                payload = json.loads(request.body.decode("utf-8") or "{}")
            except (ValueError, UnicodeDecodeError):
                return JsonResponse({"error": "invalid JSON"}, status=400)
            email = str(payload.get("email") or "").strip()
            code = str(payload.get("code") or "").strip()
            cfg = plugin._load_cfg(request.user)
            client = CorridorClient(cfg.hosted_url, user_agent="nil-corridor-webodm/0.3")
            try:
                resp = client.verify_code(email, code)
            except CorridorError as exc:
                return JsonResponse({"error": str(exc)}, status=400)
            if client.token:
                plugin._save_cfg(request.user, {"mode": "hosted", "token": client.token})
            return JsonResponse(
                {
                    "email": resp.get("email", email),
                    "remaining_runs": resp.get("remaining_runs"),
                    "max_runs": resp.get("max_runs"),
                }
            )

        @login_required
        @require_GET
        def status_check_view(request: HttpRequest) -> JsonResponse:
            cfg = plugin._load_cfg(request.user)
            client = CorridorClient(cfg.active_url, token=cfg.active_token, user_agent="nil-corridor-webodm/0.3")
            try:
                health = client.health()
                me = client.me() if (cfg.active_token or cfg.mode == "local") else None
                return JsonResponse({"ok": True, "mode": cfg.mode, "health": health, "me": me})
            except CorridorError as exc:
                return JsonResponse({"ok": False, "error": str(exc)}, status=502)

        @login_required
        @require_GET
        def tasks_list_view(request: HttpRequest) -> JsonResponse:
            rows: list[dict[str, Any]] = []
            qs = Task.objects.select_related("project").order_by("-created_at")[:50]
            for task in qs:
                if not request.user.has_perm("view_project", task.project):
                    continue
                laz_path, laz_out = plugin._task_asset_and_out_dir(task, "corridor")
                ortho_path, ortho_out = plugin._task_asset_and_out_dir(task, "thermal_pv")
                _, canopy_out = plugin._task_asset_and_out_dir(task, "canopy")
                if laz_path is None and ortho_path is None:
                    continue
                rows.append(
                    {
                        "task_id": str(task.id),
                        "project_name": task.project.name,
                        "task_name": task.name or str(task.id),
                        "has_laz": laz_path is not None,
                        "laz_bytes": laz_path.stat().st_size if laz_path is not None else 0,
                        "has_ortho": ortho_path is not None,
                        "ortho_bytes": ortho_path.stat().st_size if ortho_path is not None else 0,
                        "extraction": read_status(laz_out) if laz_out is not None else {"state": "unavailable"},
                        "thermal_extraction": read_status(ortho_out) if ortho_out is not None else {"state": "unavailable"},
                        "canopy_extraction": read_status(canopy_out) if canopy_out is not None else {"state": "unavailable"},
                    }
                )
            return JsonResponse({"tasks": rows})

        @login_required
        @require_POST
        def extract_view(request: HttpRequest, task_id: str) -> JsonResponse:
            task = plugin._authorized_task(request, task_id)
            try:
                payload = json.loads(request.body.decode("utf-8") or "{}")
            except (ValueError, UnicodeDecodeError):
                return JsonResponse({"error": "invalid JSON"}, status=400)
            job_type = str(payload.get("job_type") or "corridor").strip()
            if job_type not in TASK_JOB_TYPES:
                return JsonResponse({"error": "job_type must be 'corridor', 'thermal_pv', or 'canopy'"}, status=400)
            asset_path, out_dir = plugin._task_asset_and_out_dir(task, job_type)
            if asset_path is None or out_dir is None:
                missing = "odm_orthophoto.tif" if job_type == "thermal_pv" else "georeferenced_model.laz"
                return JsonResponse({"error": f"Task has no {missing} asset yet"}, status=400)
            options = (
                {}
                if job_type != "corridor"
                else {
                    "include_curb": bool(payload.get("include_curb", False)),
                    "curb_pair": bool(payload.get("curb_pair", False)),
                    "split_marking_color": bool(payload.get("split_marking_color", False)),
                }
            )
            cfg = plugin._load_cfg(request.user)
            if cfg.mode == "hosted" and not cfg.active_token:
                return JsonResponse({"error": "Sign in or save an API key first, or switch to Local Container mode."}, status=401)
            try:
                start_task_extraction_async(asset_path, out_dir, cfg, options=options, job_type=job_type)
            except RuntimeError as exc:
                return JsonResponse({"error": str(exc)}, status=409)
            return JsonResponse({"ok": True, "task_id": task_id, "job_type": job_type, "state": "running"})

        @login_required
        @require_GET
        def task_status_view(request: HttpRequest, task_id: str) -> JsonResponse:
            task = plugin._authorized_task(request, task_id)
            job_type = str(request.GET.get("job_type") or "corridor").strip()
            if job_type not in TASK_JOB_TYPES:
                return JsonResponse({"error": "invalid job_type"}, status=400)
            _, out_dir = plugin._task_asset_and_out_dir(task, job_type)
            if out_dir is None:
                return JsonResponse({"state": "unavailable"})
            return JsonResponse(read_status(out_dir))

        @login_required
        @require_GET
        def download_view(request: HttpRequest, task_id: str, artifact: str) -> HttpResponse:
            task = plugin._authorized_task(request, task_id)
            job_type = str(request.GET.get("job_type") or "corridor").strip()
            if job_type not in TASK_JOB_TYPES:
                raise Http404("invalid job_type")
            _, out_dir = plugin._task_asset_and_out_dir(task, job_type)
            if out_dir is None:
                raise Http404("deliverable not found")
            target = resolve_artifact_path(out_dir, artifact)
            if target is None:
                raise Http404("artifact not found")
            inline = artifact == "qa_html"
            return FileResponse(
                target.open("rb"),
                as_attachment=not inline,
                filename=target.name,
                content_type=MIME_BY_ARTIFACT.get(artifact, "application/octet-stream"),
            )

        @login_required
        @require_POST
        def upload_extract_view(request: HttpRequest) -> JsonResponse:
            job_type = str(request.POST.get("job_type") or "").strip()
            if job_type not in UPLOAD_JOB_TYPES:
                return JsonResponse({"error": "job_type must be 'gpr' or 'sonar'"}, status=400)
            uploaded = request.FILES.get("file")
            if uploaded is None:
                return JsonResponse({"error": "file is required"}, status=400)
            filename = Path(str(uploaded.name or "")).name
            allowed = UPLOAD_EXTS[job_type]
            if not filename.lower().endswith(allowed):
                return JsonResponse({"error": f"unsupported {job_type} file type"}, status=400)
            cfg = plugin._load_cfg(request.user)
            if cfg.mode == "hosted" and not cfg.active_token:
                return JsonResponse({"error": "Sign in or save an API key first, or switch to Local Container mode."}, status=401)
            job_id = uuid.uuid4().hex
            job_dir = plugin._upload_job_dir(request.user, job_id)
            job_dir.mkdir(parents=True, exist_ok=True)
            input_path = job_dir / filename
            with input_path.open("wb") as fh:
                for chunk in uploaded.chunks():
                    fh.write(chunk)
            try:
                start_task_extraction_async(input_path, job_dir, cfg, options={}, job_type=job_type)
            except RuntimeError as exc:
                return JsonResponse({"error": str(exc)}, status=409)
            return JsonResponse({"ok": True, "job_id": job_id, "job_type": job_type, "state": "running"})

        @login_required
        @require_GET
        def upload_status_view(request: HttpRequest, job_id: str) -> JsonResponse:
            job_dir = plugin._upload_job_dir(request.user, job_id)
            if not job_dir.is_dir():
                return JsonResponse({"state": "unavailable"})
            return JsonResponse(read_status(job_dir))

        @login_required
        @require_GET
        def upload_download_view(request: HttpRequest, job_id: str, artifact: str) -> HttpResponse:
            job_dir = plugin._upload_job_dir(request.user, job_id)
            target = resolve_artifact_path(job_dir, artifact)
            if target is None:
                raise Http404("artifact not found")
            inline = artifact == "qa_html"
            return FileResponse(
                target.open("rb"),
                as_attachment=not inline,
                filename=target.name,
                content_type=MIME_BY_ARTIFACT.get(artifact, "application/octet-stream"),
            )

        return [
            MountPoint(r"settings$", settings_view),
            MountPoint(r"auth/code$", auth_code_view),
            MountPoint(r"auth/verify$", auth_verify_view),
            MountPoint(r"status$", status_check_view),
            MountPoint(r"tasks$", tasks_list_view),
            MountPoint(r"tasks/(?P<task_id>[0-9a-fA-F-]+)/extract$", extract_view),
            MountPoint(r"tasks/(?P<task_id>[0-9a-fA-F-]+)/status$", task_status_view),
            MountPoint(r"tasks/(?P<task_id>[0-9a-fA-F-]+)/download/(?P<artifact>[a-z_]+)$", download_view),
            MountPoint(r"uploads$", upload_extract_view),
            MountPoint(r"uploads/(?P<job_id>[0-9a-fA-F-]+)/status$", upload_status_view),
            MountPoint(r"uploads/(?P<job_id>[0-9a-fA-F-]+)/download/(?P<artifact>[a-z_]+)$", upload_download_view),
        ]
