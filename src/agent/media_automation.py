"""Desktop & Media Automation: safe Pillow batch processor and Photoshop .jsx bridge."""

from __future__ import annotations

import importlib.util
import json
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, Protocol

from agent.workspace_tools import WorkspacePathDeniedError, WorkspaceToolError, resolve_safe_path

OutputFormat = Literal["PNG", "JPEG", "WEBP"]

SUPPORTED_IMAGE_EXTS: frozenset[str] = frozenset(
    {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
)


class MediaAutomationError(ValueError):
    """Raised when a media automation request is invalid or cannot be executed."""


def check_media_capabilities() -> dict[str, bool]:
    """Report optional desktop/media dependency availability without importing heavy modules."""
    pillow_ok = importlib.util.find_spec("PIL") is not None
    com_ok = importlib.util.find_spec("win32com") is not None
    return {"pillow": pillow_ok, "photoshop_com": com_ok}


def build_safe_output_path(
    workspace_root: Path,
    source_rel_path: str,
    *,
    output_dir_rel: str = "output",
    suffix: str = "_edited",
    target_format: OutputFormat | None = None,
) -> tuple[Path, str]:
    """Return a guaranteed non-overwriting output path inside workspace_root.

    Original files are never overwritten; if `<stem><suffix><ext>` already exists,
    numeric suffixes `_1`, `_2`, ... are appended automatically.
    """
    src_path = resolve_safe_path(workspace_root, source_rel_path)
    out_dir = resolve_safe_path(workspace_root, output_dir_rel or "output")
    out_dir.mkdir(parents=True, exist_ok=True)

    ext_map = {"PNG": ".png", "JPEG": ".jpg", "WEBP": ".webp"}
    ext = ext_map[target_format] if target_format else (src_path.suffix.lower() or ".png")
    stem = src_path.stem
    candidate = out_dir / f"{stem}{suffix}{ext}"
    counter = 1
    while candidate.exists() or candidate.resolve() == src_path.resolve():
        candidate = out_dir / f"{stem}{suffix}_{counter}{ext}"
        counter += 1

    # Double-check resolved path stays strictly inside workspace_root.
    resolved_root = workspace_root.resolve()
    rel = candidate.resolve().relative_to(resolved_root).as_posix()
    return candidate, rel


@dataclass(frozen=True, slots=True)
class PillowBatchOptions:
    """Batch image editing parameters for non-Photoshop workflows."""

    width: int | None = None
    height: int | None = None
    brightness: float = 1.0
    contrast: float = 1.0
    watermark_text: str | None = None
    output_format: OutputFormat | None = None
    output_dir: str = "output"


def process_image_batch(
    workspace_root: Path,
    input_paths: Sequence[str],
    options: PillowBatchOptions,
) -> list[dict[str, Any]]:
    """Apply safe batch edits with Pillow and save each result to a brand-new file."""
    if not input_paths:
        raise MediaAutomationError("At least one input image path is required.")
    try:
        from PIL import Image, ImageDraw, ImageEnhance
    except ImportError as exc:
        raise MediaAutomationError(
            "Pillow is not installed. Install it to run fast batch image edits."
        ) from exc

    results: list[dict[str, Any]] = []
    for rel_in in input_paths:
        src = resolve_safe_path(workspace_root, rel_in)
        if not src.exists() or not src.is_file():
            raise WorkspaceToolError(f"Input image not found: {rel_in}")
        if src.suffix.lower() not in SUPPORTED_IMAGE_EXTS:
            raise MediaAutomationError(f"Unsupported image extension: {src.suffix}")

        out_path, out_rel = build_safe_output_path(
            workspace_root,
            rel_in,
            output_dir_rel=options.output_dir,
            suffix="_edited",
            target_format=options.output_format,
        )

        with Image.open(src) as img:
            work = img.copy()
            if options.width or options.height:
                orig_w, orig_h = work.size
                new_w = options.width or round(orig_w * (options.height / orig_h))  # type: ignore[operator]
                new_h = options.height or round(orig_h * (options.width / orig_w))  # type: ignore[operator]
                if new_w < 1 or new_h < 1 or new_w > 8192 or new_h > 8192:
                    raise MediaAutomationError("Target dimensions must be between 1 and 8192.")
                work = work.resize((new_w, new_h), Image.Resampling.LANCZOS)

            if options.brightness != 1.0:
                work = ImageEnhance.Brightness(work).enhance(max(0.1, min(3.0, options.brightness)))
            if options.contrast != 1.0:
                work = ImageEnhance.Contrast(work).enhance(max(0.1, min(3.0, options.contrast)))

            if options.watermark_text and options.watermark_text.strip():
                draw = ImageDraw.Draw(work)
                text = options.watermark_text.strip()[:80]
                margin = 12
                w, h = work.size
                draw.text((margin, max(margin, h - 28)), text, fill=(255, 255, 255))

            detected_fmt = img.format if img.format in {"PNG", "JPEG", "WEBP"} else "PNG"
            fmt = options.output_format or detected_fmt
            if fmt == "JPEG" and work.mode not in ("RGB", "L"):
                work = work.convert("RGB")
            work.save(out_path, format=fmt)
            results.append(
                {
                    "source": rel_in,
                    "output": out_rel,
                    "width": work.size[0],
                    "height": work.size[1],
                    "format": fmt,
                }
            )
    return results


@dataclass(frozen=True, slots=True)
class PhotoshopScriptSpec:
    """Declarative ExtendScript (.jsx) specification for Photoshop automation."""

    source_path: str
    output_dir: str = "output"
    output_format: OutputFormat = "PNG"
    action_name: str | None = None
    action_set: str | None = None
    text_layer_name: str | None = None
    text_layer_value: str | None = None
    brightness: int | None = None
    contrast: int | None = None


def render_photoshop_jsx(
    *,
    source_abs: Path,
    output_abs: Path,
    spec: PhotoshopScriptSpec,
) -> str:
    """Render a safe, self-contained ExtendScript (.jsx) string that never overwrites source."""
    if source_abs.resolve() == output_abs.resolve():
        raise MediaAutomationError("Photoshop export path must differ from source file.")

    lines: list[str] = [
        "// Auto-generated by Agent Phase 04 (Desktop & Media Automation)",
        "// Safe export: original file is never overwritten.",
        "#target photoshop",
        "app.displayDialogs = DialogModes.NO;",
        f"var srcFile = new File({json.dumps(str(source_abs))});",
        f"var outFile = new File({json.dumps(str(output_abs))});",
        "var doc = app.open(srcFile);",
        "try {",
    ]

    if spec.text_layer_name and spec.text_layer_value is not None:
        lines.extend(
            [
                f"  var targetLayer = doc.artLayers.getByName({json.dumps(spec.text_layer_name)});",
                "  if (targetLayer.kind == LayerKind.TEXT) {",
                f"    targetLayer.textItem.contents = {json.dumps(spec.text_layer_value)};",
                "  }",
            ]
        )

    if spec.brightness is not None or spec.contrast is not None:
        b_val = max(-150, min(150, int(spec.brightness or 0)))
        c_val = max(-50, min(100, int(spec.contrast or 0)))
        lines.append(f"  doc.activeLayer.adjustBrightnessContrast({b_val}, {c_val});")

    if spec.action_name and spec.action_set:
        lines.append(
            f"  app.doAction({json.dumps(spec.action_name)}, {json.dumps(spec.action_set)});"
        )

    if spec.output_format == "JPEG":
        lines.extend(
            [
                "  var saveOpts = new JPEGSaveOptions();",
                "  saveOpts.quality = 10;",
                "  doc.saveAs(outFile, saveOpts, true, Extension.LOWERCASE);",
            ]
        )
    else:
        lines.extend(
            [
                "  var saveOpts = new PNGSaveOptions();",
                "  doc.saveAs(outFile, saveOpts, true, Extension.LOWERCASE);",
            ]
        )

    lines.extend(
        [
            "} finally {",
            "  doc.close(SaveOptions.DONOTSAVECHANGES);",
            "}",
        ]
    )
    return "\n".join(lines) + "\n"


class PhotoshopExecutor(Protocol):
    """Abstraction for running generated .jsx scripts in Photoshop (mockable in tests)."""

    def run_script(self, script_path: Path) -> dict[str, Any]: ...


class WindowsPhotoshopCOMExecutor:
    """Best-effort COM automation bridge using pywin32 when installed on Windows."""

    def run_script(self, script_path: Path) -> dict[str, Any]:
        try:
            import win32com.client  # type: ignore[import-not-found]
        except ImportError as exc:
            raise MediaAutomationError(
                "pywin32 is not installed. Script was saved safely; run it in Photoshop manually."
            ) from exc
        ps_app = win32com.client.Dispatch("Photoshop.Application")
        ps_app.DoJavaScriptFile(str(script_path))
        return {"executed": True, "backend": "win32com"}


def generate_photoshop_jsx(
    workspace_root: Path,
    spec: PhotoshopScriptSpec,
    *,
    execute: bool = False,
    executor: PhotoshopExecutor | None = None,
) -> dict[str, Any]:
    """Generate a safe ExtendScript (.jsx) inside workspace_root and optionally execute it."""
    src_abs = resolve_safe_path(workspace_root, spec.source_path)
    out_abs, out_rel = build_safe_output_path(
        workspace_root,
        spec.source_path,
        output_dir_rel=spec.output_dir,
        suffix="_ps",
        target_format=spec.output_format,
    )
    script_abs, script_rel = build_safe_output_path(
        workspace_root,
        f"{Path(spec.source_path).stem}.jsx",
        output_dir_rel=spec.output_dir,
        suffix="_script",
        target_format=None,
    )
    # Keep script extension strictly .jsx even if build_safe_output_path derived something else.
    if script_abs.suffix.lower() != ".jsx":
        script_abs = script_abs.with_suffix(".jsx")
        script_rel = script_abs.resolve().relative_to(workspace_root.resolve()).as_posix()

    jsx_code = render_photoshop_jsx(source_abs=src_abs, output_abs=out_abs, spec=spec)
    script_abs.write_text(jsx_code, encoding="utf-8")

    result: dict[str, Any] = {
        "script_path": script_rel,
        "output_path": out_rel,
        "source_path": spec.source_path,
        "jsx": jsx_code,
        "executed": False,
    }
    if execute:
        runner = executor or WindowsPhotoshopCOMExecutor()
        exec_res = runner.run_script(script_abs)
        result["executed"] = bool(exec_res.get("executed", False))
        result["execution"] = exec_res
    return result


__all__ = [
    "MediaAutomationError",
    "OutputFormat",
    "PhotoshopExecutor",
    "PhotoshopScriptSpec",
    "PillowBatchOptions",
    "SUPPORTED_IMAGE_EXTS",
    "WindowsPhotoshopCOMExecutor",
    "WorkspacePathDeniedError",
    "build_safe_output_path",
    "check_media_capabilities",
    "generate_photoshop_jsx",
    "process_image_batch",
    "render_photoshop_jsx",
]
